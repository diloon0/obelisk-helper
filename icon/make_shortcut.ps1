# Makes the Start menu shortcut "Obelisk Helper" that the taskbar uses for pinning.
# The shortcut carries the same app ID as the helper's window (app.py sets "ObeliskHelper.App"),
# so Windows knows the running window belongs to it: pinning the window pins this shortcut
# (the helper's icon, and it starts the helper) instead of plain Python.
$ErrorActionPreference = "Stop"
$here    = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)   # the helper's folder
$appId   = "ObeliskHelper.App"
$pyw     = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { $pyw = Join-Path (Split-Path (Get-Command python.exe).Source) "pythonw.exe" }
$lnk     = Join-Path ([Environment]::GetFolderPath("Programs")) "Obelisk Helper.lnk"

$sh = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$sh.TargetPath       = $pyw
$sh.Arguments        = '"' + (Join-Path $here "app.py") + '"'
$sh.WorkingDirectory = $here
$sh.IconLocation     = (Join-Path $here "icon\obelisk_helper.ico") + ",0"
$sh.Description      = "Obelisk Helper"
$sh.Save()

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class AppIdWriter {
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    public struct PropertyKey { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Sequential)]
    public struct PropVariant { public ushort vt; public ushort r1, r2, r3; public IntPtr p; public IntPtr p2; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        int GetCount(out uint c);
        int GetAt(uint i, out PropertyKey k);
        int GetValue(ref PropertyKey k, out PropVariant v);
        int SetValue(ref PropertyKey k, ref PropVariant v);
        int Commit();
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bc, int flags, ref Guid iid,
        [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
    public static void Set(string lnk, string id) {
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
        IPropertyStore st;
        SHGetPropertyStoreFromParsingName(lnk, IntPtr.Zero, 2 /* GPS_READWRITE */, ref iid, out st);
        PropertyKey key = new PropertyKey { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
        PropVariant v = new PropVariant { vt = 31 /* VT_LPWSTR */, p = Marshal.StringToCoTaskMemUni(id) };
        Marshal.ThrowExceptionForHR(st.SetValue(ref key, ref v));
        Marshal.ThrowExceptionForHR(st.Commit());
        Marshal.FreeCoTaskMem(v.p);
        Marshal.ReleaseComObject(st);
    }
    public static string Get(string lnk) {
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
        IPropertyStore st;
        SHGetPropertyStoreFromParsingName(lnk, IntPtr.Zero, 0, ref iid, out st);
        PropertyKey key = new PropertyKey { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
        PropVariant v;
        st.GetValue(ref key, out v);
        string s = v.vt == 31 ? Marshal.PtrToStringUni(v.p) : null;
        Marshal.ReleaseComObject(st);
        return s;
    }
}
"@
[AppIdWriter]::Set($lnk, $appId)
"Shortcut: $lnk"
"Starts:   $pyw $($sh.Arguments)"
"App ID:   $([AppIdWriter]::Get($lnk))"
