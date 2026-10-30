using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security;

namespace SoulProjectCredential
{
    public sealed class CredentialRecord : IDisposable
    {
        public SecureString Key { get; private set; }
        public string Endpoint { get; private set; }
        internal CredentialRecord(SecureString key, string endpoint) { Key = key; Endpoint = endpoint; }
        public void Dispose() { if (Key != null) { Key.Dispose(); Key = null; } }
        public override string ToString() { return "SoulCredential([REDACTED])"; }
    }

    public static class Native
    {
        private const uint Generic = 1;
        private const uint LocalMachine = 2;
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct Credential
        {
            public uint Flags;
            public uint Type;
            [MarshalAs(UnmanagedType.LPWStr)] public string TargetName;
            [MarshalAs(UnmanagedType.LPWStr)] public string Comment;
            public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
            public uint CredentialBlobSize;
            public IntPtr CredentialBlob;
            public uint Persist;
            public uint AttributeCount;
            public IntPtr Attributes;
            [MarshalAs(UnmanagedType.LPWStr)] public string TargetAlias;
            [MarshalAs(UnmanagedType.LPWStr)] public string UserName;
        }
        [DllImport("advapi32.dll", EntryPoint = "CredWriteW", CharSet = CharSet.Unicode, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool CredWrite(ref Credential credential, uint flags);
        [DllImport("advapi32.dll", EntryPoint = "CredReadW", CharSet = CharSet.Unicode, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool CredRead(string target, uint type, uint flags, out IntPtr credential);
        [DllImport("advapi32.dll")]
        private static extern void CredFree(IntPtr buffer);
        [DllImport("advapi32.dll", EntryPoint = "CredDeleteW", CharSet = CharSet.Unicode, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool CredDelete(string target, uint type, uint flags);

        private static Exception Failure(string code, int win32)
        {
            // Do not use Win32Exception.Message: OS prose is not this API's output.
            return new InvalidOperationException(code + " WIN32=" + win32.ToString(System.Globalization.CultureInfo.InvariantCulture));
        }
        private static bool BearerCharacter(char value)
        {
            return (value >= 'a' && value <= 'z') || (value >= 'A' && value <= 'Z') ||
                   (value >= '0' && value <= '9') || "-._~+/=".IndexOf(value) >= 0;
        }
        public static void Write(string target, string endpoint, SecureString key)
        {
            if (key == null || key.Length == 0 || key.Length > 1280) { throw Failure("INVALID_KEY", 0); }
            IntPtr buffer = IntPtr.Zero;
            try
            {
                buffer = Marshal.SecureStringToBSTR(key);
                for (int index = 0; index < key.Length; index++)
                {
                    if (!BearerCharacter((char)Marshal.ReadInt16(buffer, index * 2))) { throw Failure("INVALID_KEY", 0); }
                }
                Credential credential = new Credential();
                credential.Type = Generic;
                credential.TargetName = target;
                credential.Comment = endpoint;
                credential.CredentialBlob = buffer;
                credential.CredentialBlobSize = checked((uint)(key.Length * 2));
                credential.Persist = LocalMachine;
                credential.UserName = "Soul model endpoint";
                if (!CredWrite(ref credential, 0)) { throw Failure("CREDENTIAL_WRITE_FAILED", Marshal.GetLastWin32Error()); }
            }
            finally { if (buffer != IntPtr.Zero) { Marshal.ZeroFreeBSTR(buffer); } }
        }
        public static CredentialRecord Read(string target)
        {
            IntPtr pointer;
            if (!CredRead(target, Generic, 0, out pointer))
            {
                int error = Marshal.GetLastWin32Error();
                throw Failure(error == 1168 ? "CREDENTIAL_NOT_FOUND" : "CREDENTIAL_READ_FAILED", error);
            }
            Credential credential = new Credential();
            SecureString secret = new SecureString();
            try
            {
                credential = (Credential)Marshal.PtrToStructure(pointer, typeof(Credential));
                if (credential.CredentialBlob == IntPtr.Zero || credential.CredentialBlobSize == 0 ||
                    credential.CredentialBlobSize > 2560 || credential.CredentialBlobSize % 2 != 0)
                { throw Failure("INVALID_STORED_CREDENTIAL", 0); }
                for (int index = 0; index < credential.CredentialBlobSize; index += 2)
                {
                    char value = (char)Marshal.ReadInt16(credential.CredentialBlob, index);
                    if (!BearerCharacter(value)) { throw Failure("INVALID_STORED_CREDENTIAL", 0); }
                    secret.AppendChar(value);
                }
                secret.MakeReadOnly();
                CredentialRecord result = new CredentialRecord(secret, credential.Comment);
                secret = null;
                return result;
            }
            finally
            {
                if (secret != null) { secret.Dispose(); }
                if (credential.CredentialBlob != IntPtr.Zero && credential.CredentialBlobSize <= 2560)
                {
                    for (int index = 0; index < credential.CredentialBlobSize; index++) { Marshal.WriteByte(credential.CredentialBlob, index, 0); }
                }
                CredFree(pointer);
            }
        }
        public static void DeleteSynthetic(string target)
        {
            const string prefix = "Soul/Xhhemoing-Soul/test/";
            Guid ident;
            if (target == null || !target.StartsWith(prefix, StringComparison.Ordinal) ||
                !Guid.TryParseExact(target.Substring(prefix.Length), "D", out ident))
            { throw Failure("TEST_TARGET_REQUIRED", 0); }
            if (!CredDelete(target, Generic, 0))
            {
                int error = Marshal.GetLastWin32Error();
                if (error != 1168) { throw Failure("CREDENTIAL_DELETE_FAILED", error); }
            }
        }
        public static bool StartWithOutput(Process process)
        {
            // Hidden child processes can lose inherited Windows standard
            // handles in a piped host. Forward their two streams explicitly.
            process.StartInfo.RedirectStandardOutput = true;
            process.StartInfo.RedirectStandardError = true;
            process.StartInfo.StandardOutputEncoding = new System.Text.UTF8Encoding(false);
            process.StartInfo.StandardErrorEncoding = new System.Text.UTF8Encoding(false);
            process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs args)
            { if (args.Data != null) { Console.Out.WriteLine(args.Data); } };
            process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs args)
            { if (args.Data != null) { Console.Error.WriteLine(args.Data); } };
            if (!process.Start()) { return false; }
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            return true;
        }
    }
}
