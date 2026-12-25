# -*- coding: utf-8 -*-
"""Windows TSF system input method enumeration and global enforcement guard."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import sys
import uuid
import winreg


TF_PROFILETYPE_INPUTPROCESSOR = 1
TF_PROFILETYPE_KEYBOARDLAYOUT = 2
TF_IPP_FLAG_ACTIVE = 0x00000001
TF_IPP_FLAG_ENABLED = 0x00000002
TF_IPPMF_DONTCARECURRENTINPUTLANGUAGE = 0x00000004
TF_IPPMF_FORSESSION = 0x20000000
WM_INPUTLANGCHANGEREQUEST = 0x0050
LOCALE_SLOCALIZEDDISPLAYNAME = 0x00000002
CHECK_INTERVAL_MS = 500


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, text):
        parsed = uuid.UUID(text)
        guid = cls()
        guid.Data1, guid.Data2, guid.Data3 = parsed.fields[0], parsed.fields[1], parsed.fields[2]
        tail = parsed.bytes[8:]
        for index in range(8):
            guid.Data4[index] = tail[index]
        return guid

    def to_str(self):
        return str(uuid.UUID(fields=(
            self.Data1, self.Data2, self.Data3,
            self.Data4[0], self.Data4[1],
            int.from_bytes(bytes(self.Data4[2:]), "big"),
        )))


class TF_INPUTPROCESSORPROFILE(ctypes.Structure):
    _fields_ = [
        ("dwProfileType", wintypes.DWORD),
        ("langid", wintypes.LANGID),
        ("clsid", GUID),
        ("guidProfile", GUID),
        ("catid", GUID),
        ("hklSubstitute", wintypes.HKL),
        ("dwCaps", wintypes.DWORD),
        ("hkl", wintypes.HKL),
        ("dwFlags", wintypes.DWORD),
    ]


CLSID_TF_InputProcessorProfiles = GUID.from_str("{33C53A50-F456-4884-B049-85FD643ECFED}")
IID_ITfInputProcessorProfiles = GUID.from_str("{1F02B6C5-7842-4EE6-8A0B-9A24183A95CA}")
IID_ITfInputProcessorProfileMgr = GUID.from_str("{71C6E74C-0F28-11D8-A82A-00065B84435C}")
GUID_TFCAT_TIP_KEYBOARD = GUID.from_str("{34745C63-B2F0-4784-8B67-5E12C8701A31}")
ZERO_GUID = "00000000-0000-0000-0000-000000000000"


@dataclass(frozen=True)
class InputMethodProfile:
    profile_id: str
    display_name: str
    profile_type: int
    langid: int
    clsid: str = ZERO_GUID
    guid_profile: str = ZERO_GUID
    hkl: int = 0
    active: bool = False

    @property
    def tip_string(self):
        if self.profile_type == TF_PROFILETYPE_INPUTPROCESSOR:
            return f"{self.langid:04X}:{{{self.clsid.upper()}}}{{{self.guid_profile.upper()}}}"
        layout = self.hkl & 0xFFFFFFFF
        return f"{self.langid:04X}:{layout:08X}"


def make_profile_id(profile_type, langid, clsid=ZERO_GUID, guid_profile=ZERO_GUID, hkl=0):
    if profile_type == TF_PROFILETYPE_INPUTPROCESSOR:
        return f"tip:{langid:04X}:{clsid.lower()}:{guid_profile.lower()}"
    return f"hkl:{langid:04X}:{int(hkl or 0) & 0xFFFFFFFF:08X}"


def parse_profile_id(profile_id):
    if not isinstance(profile_id, str) or ":" not in profile_id:
        return None
    parts = profile_id.strip().split(":")
    try:
        if parts[0] == "tip" and len(parts) == 4:
            langid = int(parts[1], 16)
            clsid = str(uuid.UUID(parts[2]))
            guid_profile = str(uuid.UUID(parts[3]))
            return InputMethodProfile(
                profile_id=make_profile_id(TF_PROFILETYPE_INPUTPROCESSOR, langid, clsid, guid_profile),
                display_name=profile_id,
                profile_type=TF_PROFILETYPE_INPUTPROCESSOR,
                langid=langid,
                clsid=clsid,
                guid_profile=guid_profile,
            )
        if parts[0] == "hkl" and len(parts) == 3:
            langid = int(parts[1], 16)
            hkl = int(parts[2], 16)
            return InputMethodProfile(
                profile_id=make_profile_id(TF_PROFILETYPE_KEYBOARDLAYOUT, langid, hkl=hkl),
                display_name=profile_id,
                profile_type=TF_PROFILETYPE_KEYBOARDLAYOUT,
                langid=langid,
                hkl=hkl,
            )
    except ValueError:
        return None
    return None


def _vtable(ptr):
    return ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents


def _com_release(ptr):
    if ptr and ptr.value:
        release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(_vtable(ptr)[2])
        release(ptr)
        ptr.value = None


def _locale_display_name(langid):
    if sys.platform != "win32":
        return f"0x{langid:04X}"
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    buf = ctypes.create_unicode_buffer(128)
    if kernel32.GetLocaleInfoW(langid, LOCALE_SLOCALIZEDDISPLAYNAME, buf, len(buf)):
        return buf.value
    return f"0x{langid:04X}"


def _keyboard_layout_text(hkl):
    if sys.platform != "win32" or not hkl:
        return ""
    val = int(hkl) & 0xFFFFFFFF
    candidates = [f"{val:08X}", f"{(val >> 16) & 0xFFFF:08X}", f"{val & 0xFFFF:08X}"]
    for key_name in candidates:
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                rf"SYSTEM\CurrentControlSet\Control\Keyboard Layouts\{key_name}",
            ) as key:
                text, _ = winreg.QueryValueEx(key, "Layout Text")
                if text:
                    return str(text)
        except OSError:
            pass
    return ""


class WindowsTsfBackend:
    """Pure-ctypes wrapper around Windows ITfInputProcessorProfileMgr / input.dll."""

    def __init__(self):
        self._ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        self._oleaut32 = ctypes.WinDLL("oleaut32", use_last_error=True)
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]
        self._user32.GetForegroundWindow.restype = wintypes.HWND
        self._user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self._user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
        self._user32.GetKeyboardLayout.restype = wintypes.HKL
        self._user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self._user32.PostMessageW.restype = wintypes.BOOL
        self._input_dll = None
        try:
            dll = ctypes.WinDLL("input.dll", use_last_error=True)
            dll.SetDefaultLayoutOrTip.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
            dll.SetDefaultLayoutOrTip.restype = wintypes.BOOL
            self._input_dll = dll
        except (OSError, AttributeError):
            self._input_dll = None

    def _create_tsf(self):
        # COINIT_APARTMENTTHREADED = 0x2; RPC_E_CHANGED_MODE is fine if already initialized.
        self._ole32.CoInitializeEx(None, 2)
        mgr = ctypes.c_void_p()
        prof = ctypes.c_void_p()
        hr1 = self._ole32.CoCreateInstance(
            ctypes.byref(CLSID_TF_InputProcessorProfiles), None, 1,
            ctypes.byref(IID_ITfInputProcessorProfileMgr), ctypes.byref(mgr),
        )
        if hr1 != 0 or not mgr.value:
            raise OSError(f"无法初始化 Windows 输入法管理器 (0x{hr1 & 0xFFFFFFFF:08X})")
        hr2 = self._ole32.CoCreateInstance(
            ctypes.byref(CLSID_TF_InputProcessorProfiles), None, 1,
            ctypes.byref(IID_ITfInputProcessorProfiles), ctypes.byref(prof),
        )
        if hr2 != 0 or not prof.value:
            _com_release(mgr)
            raise OSError(f"无法读取 Windows 输入法配置 (0x{hr2 & 0xFFFFFFFF:08X})")
        return mgr, prof

    def list_profiles(self):
        mgr, prof_iface = self._create_tsf()
        enum_ptr = ctypes.c_void_p()
        try:
            mgr_vt = _vtable(mgr)
            enum_fn = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.LANGID, ctypes.POINTER(ctypes.c_void_p),
            )(mgr_vt[6])
            hr = enum_fn(mgr, 0, ctypes.byref(enum_ptr))
            if hr != 0 or not enum_ptr.value:
                return []

            prof_vt = _vtable(prof_iface)
            get_desc = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.LANGID,
                ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_wchar_p),
            )(prof_vt[12])

            enum_vt = _vtable(enum_ptr)
            next_fn = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.ULONG,
                ctypes.POINTER(TF_INPUTPROCESSORPROFILE), ctypes.POINTER(wintypes.ULONG),
            )(enum_vt[4])

            results = []
            seen = set()
            kbd_cat = GUID_TFCAT_TIP_KEYBOARD.to_str().lower()
            while True:
                item = TF_INPUTPROCESSORPROFILE()
                fetched = wintypes.ULONG(0)
                if next_fn(enum_ptr, 1, ctypes.byref(item), ctypes.byref(fetched)) != 0 or fetched.value == 0:
                    break
                if not (item.dwFlags & TF_IPP_FLAG_ENABLED) or item.langid == 0:
                    continue
                if item.dwProfileType == TF_PROFILETYPE_INPUTPROCESSOR:
                    if item.catid.to_str().lower() != kbd_cat:
                        continue
                    clsid_str = item.clsid.to_str()
                    guid_str = item.guidProfile.to_str()
                    desc = ""
                    bstr = ctypes.c_wchar_p()
                    if get_desc(prof_iface, ctypes.byref(item.clsid), item.langid,
                                ctypes.byref(item.guidProfile), ctypes.byref(bstr)) == 0:
                        desc = bstr.value or ""
                        self._oleaut32.SysFreeString(ctypes.cast(bstr, ctypes.c_void_p))
                    lang_label = _locale_display_name(item.langid)
                    display = f"{desc} · {lang_label}" if desc else lang_label
                    pid = make_profile_id(item.dwProfileType, item.langid, clsid_str, guid_str)
                    if pid in seen:
                        continue
                    seen.add(pid)
                    results.append(InputMethodProfile(
                        profile_id=pid,
                        display_name=display,
                        profile_type=item.dwProfileType,
                        langid=int(item.langid),
                        clsid=clsid_str,
                        guid_profile=guid_str,
                        hkl=int(item.hkl or 0),
                        active=bool(item.dwFlags & TF_IPP_FLAG_ACTIVE),
                    ))
                elif item.dwProfileType == TF_PROFILETYPE_KEYBOARDLAYOUT:
                    hkl_val = int(item.hkl or 0)
                    if not hkl_val:
                        continue
                    lang_label = _locale_display_name(item.langid)
                    layout = _keyboard_layout_text(hkl_val)
                    display = f"{lang_label} · {layout}" if layout else lang_label
                    pid = make_profile_id(item.dwProfileType, item.langid, hkl=hkl_val)
                    if pid in seen:
                        continue
                    seen.add(pid)
                    results.append(InputMethodProfile(
                        profile_id=pid,
                        display_name=display,
                        profile_type=item.dwProfileType,
                        langid=int(item.langid),
                        hkl=hkl_val,
                        active=bool(item.dwFlags & TF_IPP_FLAG_ACTIVE),
                    ))
            return results
        finally:
            _com_release(enum_ptr)
            _com_release(prof_iface)
            _com_release(mgr)

    def activate_profile(self, profile, set_default=True):
        mgr, prof_iface = self._create_tsf()
        try:
            mgr_vt = _vtable(mgr)
            activate_fn = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.DWORD, wintypes.LANGID,
                ctypes.POINTER(GUID), ctypes.POINTER(GUID), wintypes.HKL, wintypes.DWORD,
            )(mgr_vt[3])
            clsid = GUID.from_str(profile.clsid)
            guid_profile = GUID.from_str(profile.guid_profile)
            flags = TF_IPPMF_FORSESSION | TF_IPPMF_DONTCARECURRENTINPUTLANGUAGE
            hr = activate_fn(
                mgr, profile.profile_type, profile.langid,
                ctypes.byref(clsid), ctypes.byref(guid_profile),
                wintypes.HKL(profile.hkl or 0), flags,
            )
            if hr != 0:
                raise OSError(f"切换输入法失败 (0x{hr & 0xFFFFFFFF:08X})")
            if set_default and self._input_dll is not None:
                try:
                    self._input_dll.SetDefaultLayoutOrTip(profile.tip_string, 0)
                except OSError:
                    pass
            # Also nudge foreground window when its keyboard language differs.
            fg = self._user32.GetForegroundWindow()
            if fg:
                tid = self._user32.GetWindowThreadProcessId(fg, None)
                if tid:
                    cur_hkl = int(self._user32.GetKeyboardLayout(tid) or 0)
                    target_hkl = profile.hkl if profile.hkl else (profile.langid | (profile.langid << 16))
                    if (cur_hkl & 0xFFFF) != (profile.langid & 0xFFFF) or (
                        profile.profile_type == TF_PROFILETYPE_KEYBOARDLAYOUT
                        and (cur_hkl & 0xFFFFFFFF) != (target_hkl & 0xFFFFFFFF)
                    ):
                        self._user32.PostMessageW(fg, WM_INPUTLANGCHANGEREQUEST, 0, target_hkl)
            return True
        finally:
            _com_release(prof_iface)
            _com_release(mgr)

    def foreground_langid(self):
        fg = self._user32.GetForegroundWindow()
        if not fg:
            return None
        tid = self._user32.GetWindowThreadProcessId(fg, None)
        if not tid:
            return None
        cur_hkl = int(self._user32.GetKeyboardLayout(tid) or 0)
        return cur_hkl & 0xFFFF if cur_hkl else None


class InputMethodGuard:
    """High-level input method manager with drift detection and forced switching."""

    def __init__(self, backend=None):
        self._backend = backend if backend is not None else (
            WindowsTsfBackend() if sys.platform == "win32" else None
        )
        self._last_foreground_lang = None

    def list_profiles(self):
        if self._backend is None:
            return []
        return list(self._backend.list_profiles())

    def active_profile(self):
        for profile in self.list_profiles():
            if profile.active:
                return profile
        return None

    def resolve(self, profile_id):
        if not profile_id:
            return None
        for profile in self.list_profiles():
            if profile.profile_id == profile_id:
                return profile
        return parse_profile_id(profile_id)

    def apply_target(self, profile_id, set_default=True):
        if self._backend is None:
            return False
        target = self.resolve(profile_id)
        if target is None:
            raise OSError("未找到指定的系统输入法")
        return bool(self._backend.activate_profile(target, set_default=set_default))

    def enforce(self, target_profile_id):
        """Ensure the configured system IME remains active; return True if switched."""
        if self._backend is None or not target_profile_id:
            return False
        profiles = self.list_profiles()
        target = next((p for p in profiles if p.profile_id == target_profile_id), None)
        if target is None:
            target = parse_profile_id(target_profile_id)
            if target is None:
                return False
        active = next((p for p in profiles if p.active), None)
        fg_lang = self._backend.foreground_langid() if hasattr(self._backend, "foreground_langid") else None
        needs_switch = (
            active is None
            or active.profile_id != target.profile_id
            or (fg_lang is not None and fg_lang != (target.langid & 0xFFFF))
        )
        if not needs_switch:
            return False
        self._backend.activate_profile(target, set_default=False)
        return True
