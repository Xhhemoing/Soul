using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;

namespace Soul.QQReadOnly
{
    /// <summary>
    /// Bounded, passive Windows process reads. The caller must supply the approved
    /// encrypted snapshot and explicitly captured PID, image and creation time.
    /// No discovery, privilege adjustment, debugging, process launch or writes.
    /// Requires a 64-bit Windows PowerShell 7 runtime (.NET 6 or newer).
    /// </summary>
    public static class ReadOnlyQQKey
    {
        private const uint ReadOnlyProcessAccess = 0x0410;
        private const int WrappedPageSize = 5120;
        private const int WrapperSize = 1024;
        private const int ChunkSize = 1024 * 1024;
        // A candidate starts within +/-512 of alignDown(anchor,16)-1, then
        // extends 15 bytes. 576 on each side also covers the anchor itself.
        private const int AnchorMargin = 576;
        private const int Overlap = AnchorMargin * 2;
        private const int CandidateLimit = 4096;
        private const long MaximumReadBytes = 2147483648L;
        private static readonly byte[] Anchor = { 9, 72, 77, 65, 67, 95, 83, 72, 65, 49 };

        [StructLayout(LayoutKind.Sequential)]
        private struct MemoryBasicInformation
        {
            public IntPtr BaseAddress;
            public IntPtr AllocationBase;
            public uint AllocationProtect;
            public ushort PartitionId;
            public UIntPtr RegionSize;
            public uint State;
            public uint Protect;
            public uint Type;
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern IntPtr OpenProcess(uint access, bool inheritHandle, int processId);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern UIntPtr VirtualQueryEx(IntPtr process, IntPtr address,
            out MemoryBasicInformation information, UIntPtr size);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool ReadProcessMemory(IntPtr process, IntPtr address,
            [Out] byte[] buffer, UIntPtr size, out UIntPtr bytesRead);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool QueryFullProcessImageName(IntPtr process, uint flags,
            StringBuilder imageName, ref uint size);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool GetProcessTimes(IntPtr process, out long creation,
            out long exit, out long kernel, out long user);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool CloseHandle(IntPtr handle);

        /// <summary>
        /// Returns fixed status codes only. A verified key is exposed only to the
        /// consumer, once, and is never logged or stored by this class. Consumer
        /// execution time and any consumer retention are the caller's responsibility.
        /// Scan deadlines are checked around synchronous OS/crypto operations;
        /// these operations themselves cannot be preempted through this API.
        /// </summary>
        public static string ScanAndConsume(int pid, string expectedImagePath,
            long expectedCreationFileTime, string encryptedPagePath, Action<string> consumer,
            int timeoutSeconds = 45, long maxReadBytes = 1073741824L)
        {
            IntPtr process = IntPtr.Zero;
            byte[] wrappedPage = null;
            var clock = Stopwatch.StartNew();
            try
            {
                string imagePath;
                string pagePath;
                if (pid <= 0 || expectedCreationFileTime <= 0 || consumer == null ||
                    timeoutSeconds < 1 || timeoutSeconds > 60 ||
                    maxReadBytes < 1 || maxReadBytes > MaximumReadBytes ||
                    !TryLocalAbsolutePath(expectedImagePath, "QQ.exe", out imagePath) ||
                    !TryLocalAbsolutePath(encryptedPagePath, "nt_msg.db", out pagePath))
                    return "SOURCE_INVALID";

                if (!RuntimeInformation.IsOSPlatform(OSPlatform.Windows) || !Environment.Is64BitProcess)
                    return "UNSUPPORTED_PLATFORM";

                // Copy exactly the authenticated input once. No decrypted data is
                // read, and no subsequent snapshot changes influence this scan.
                wrappedPage = new byte[WrappedPageSize];
                try
                {
                    using (var source = new FileStream(pagePath, FileMode.Open, FileAccess.Read, FileShare.Read))
                    {
                        int offset = 0;
                        while (offset < wrappedPage.Length)
                        {
                            int count = source.Read(wrappedPage, offset, wrappedPage.Length - offset);
                            if (count <= 0) return "SOURCE_INVALID";
                            offset += count;
                        }
                    }
                }
                catch { return "SOURCE_INVALID"; }

                if (Expired(clock, timeoutSeconds)) return "SCAN_LIMIT";
                process = OpenProcess(ReadOnlyProcessAccess, false, pid);
                if (process == IntPtr.Zero)
                    return Marshal.GetLastWin32Error() == 5 ? "ACCESS_DENIED" : "TARGET_CHANGED";

                string identity = CheckIdentity(process, imagePath, expectedCreationFileTime);
                if (identity != null) return identity;
                Func<bool> stillMatches = () => CheckIdentity(process, imagePath, expectedCreationFileTime) == null;

                ulong address = 0;
                ulong runStart = 0;
                ulong runEnd = 0;
                long requestedBytes = 0;
                int candidates = 0;
                UIntPtr structureSize = new UIntPtr((uint)Marshal.SizeOf<MemoryBasicInformation>());
                while (true)
                {
                    if (Expired(clock, timeoutSeconds)) return "SCAN_LIMIT";
                    MemoryBasicInformation region;
                    UIntPtr result = VirtualQueryEx(process, Pointer(address), out region, structureSize);
                    if (result == UIntPtr.Zero)
                    {
                        int error = Marshal.GetLastWin32Error();
                        if (error != 87)
                            return error == 5 ? "ACCESS_DENIED" : "QUERY_FAILED";
                        // ERROR_INVALID_PARAMETER at the upper address boundary.
                        if (runEnd > runStart)
                        {
                            string code = ScanRange(process, runStart, runEnd, wrappedPage,
                                consumer, stillMatches, clock, timeoutSeconds, maxReadBytes,
                                ref requestedBytes, ref candidates);
                            if (code != null) return code;
                        }
                        return stillMatches() ? "KEY_NOT_FOUND" : "TARGET_CHANGED";
                    }

                    ulong regionStart = unchecked((ulong)region.BaseAddress.ToInt64());
                    ulong regionSize = region.RegionSize.ToUInt64();
                    if (regionSize == 0 || regionStart > long.MaxValue ||
                        regionSize > (ulong)long.MaxValue - regionStart)
                        return "QUERY_FAILED";
                    ulong regionEnd = regionStart + regionSize;
                    if (regionEnd <= address) return "QUERY_FAILED";

                    bool readable = IsEligible(region);
                    // Coalesce contiguous eligible regions, including protection
                    // changes, so +/-512 windows also span their boundaries.
                    if (runEnd > runStart && (!readable || regionStart != runEnd))
                    {
                        string code = ScanRange(process, runStart, runEnd, wrappedPage,
                            consumer, stillMatches, clock, timeoutSeconds, maxReadBytes,
                            ref requestedBytes, ref candidates);
                        if (code != null) return code;
                        runStart = runEnd = 0;
                    }
                    if (readable)
                    {
                        if (runEnd == runStart) runStart = regionStart;
                        runEnd = regionEnd;
                    }
                    address = regionEnd;
                }
            }
            catch (UnauthorizedAccessException) { return "ACCESS_DENIED"; }
            catch { return "SCAN_FAILED"; }
            finally
            {
                Clear(wrappedPage);
                if (process != IntPtr.Zero) CloseHandle(process);
            }
        }

        /// <summary>
        /// SQLCipher page-one authentication for the specified QQ format: a
        /// 1024-byte wrapper followed by one 4096-byte page. No decryption.
        /// Caller-owned arrays are not modified. Invalid input returns false.
        /// </summary>
        public static bool VerifyPage(byte[] wrappedPage, byte[] candidate)
        {
            byte[] salt = null;
            byte[] aesKey = null;
            byte[] hmacKey = null;
            byte[] authenticated = null;
            byte[] actualTag = null;
            try
            {
                if (wrappedPage == null || wrappedPage.Length != WrappedPageSize ||
                    candidate == null || candidate.Length != 16)
                    return false;
                for (int i = 0; i < candidate.Length; i++)
                    if (candidate[i] < 0x20 || candidate[i] > 0x7e) return false;

                salt = new byte[16];
                Buffer.BlockCopy(wrappedPage, WrapperSize, salt, 0, 16);
                aesKey = Rfc2898DeriveBytes.Pbkdf2(candidate, salt, 4000, HashAlgorithmName.SHA512, 32);
                for (int i = 0; i < salt.Length; i++) salt[i] ^= 0x3a;
                hmacKey = Rfc2898DeriveBytes.Pbkdf2(aesKey, salt, 2, HashAlgorithmName.SHA512, 32);

                authenticated = new byte[4052];
                Buffer.BlockCopy(wrappedPage, WrapperSize + 16, authenticated, 0, 4048);
                authenticated[4048] = 1; // Explicit little-endian page number 1.
                using (var hmac = new HMACSHA1(hmacKey)) actualTag = hmac.ComputeHash(authenticated);
                return CryptographicOperations.FixedTimeEquals(actualTag,
                    new ReadOnlySpan<byte>(wrappedPage, WrapperSize + 4064, 20));
            }
            catch { return false; }
            finally
            {
                Clear(salt);
                Clear(aesKey);
                Clear(hmacKey);
                Clear(authenticated);
                Clear(actualTag);
            }
        }

        private static string ScanRange(IntPtr process, ulong start, ulong end, byte[] wrappedPage,
            Action<string> consumer, Func<bool> stillMatches, Stopwatch clock, int timeoutSeconds,
            long maximumBytes, ref long requestedBytes, ref int candidates)
        {
            byte[] buffer = new byte[ChunkSize];
            try
            {
                ulong position = start;
                while (position < end)
                {
                    if (Expired(clock, timeoutSeconds) || requestedBytes >= maximumBytes) return "SCAN_LIMIT";
                    if (!stillMatches()) return "TARGET_CHANGED";
                    int count = (int)Math.Min((ulong)ChunkSize,
                        Math.Min(end - position, (ulong)(maximumBytes - requestedBytes)));
                    // A coalesced run may have changed since enumeration. Recheck
                    // every region in this read immediately before touching it.
                    string readable = CheckReadableSpan(process, position, count, clock, timeoutSeconds);
                    if (readable != null) return readable;
                    // Budget requested bytes, including overlap and failed reads.
                    requestedBytes += count;
                    UIntPtr received;
                    bool success = ReadProcessMemory(process, Pointer(position), buffer, new UIntPtr((uint)count), out received);
                    if (!success || received.ToUInt64() != (ulong)count)
                    {
                        int error = Marshal.GetLastWin32Error();
                        if (!stillMatches()) return "TARGET_CHANGED";
                        return error == 5 ? "ACCESS_DENIED" : "READ_FAILED";
                    }
                    if (Expired(clock, timeoutSeconds)) return "SCAN_LIMIT";
                    bool last = position + (ulong)count == end;
                    bool budgetLast = requestedBytes == maximumBytes;
                    int firstAnchor = position == start ? 0 : AnchorMargin;
                    int lastAnchor = last || budgetLast ? count - Anchor.Length : count - AnchorMargin - 1;
                    string code = InspectBuffer(buffer, count, position, firstAnchor, lastAnchor,
                        wrappedPage, consumer, stillMatches, clock, timeoutSeconds, ref candidates);
                    Clear(buffer);
                    if (code != null) return code;
                    if (last) return null;
                    if (budgetLast || count <= Overlap) return "SCAN_LIMIT";
                    position += (ulong)(count - Overlap);
                }
                return null;
            }
            finally { Clear(buffer); }
        }

        // Only fixed status codes leave this method; candidates are never returned.
        // Kept separate from native reads so synthetic byte-window regressions can
        // invoke it using reflection without weakening the public target binding.
        private static string InspectBuffer(byte[] buffer, int count, ulong address,
            int firstAnchor, int lastAnchor, byte[] wrappedPage, Action<string> consumer,
            Func<bool> stillMatches, Stopwatch clock, int timeoutSeconds, ref int candidates)
        {
            byte[] candidate = new byte[16];
            try
            {
                lastAnchor = Math.Min(lastAnchor, count - Anchor.Length);
                for (int i = Math.Max(0, firstAnchor); i <= lastAnchor; i++)
                {
                    if ((i & 4095) == 0 && Expired(clock, timeoutSeconds)) return "SCAN_LIMIT";
                    if (buffer[i] != Anchor[0]) continue;
                    int matched = 1;
                    while (matched < Anchor.Length && buffer[i + matched] == Anchor[matched]) matched++;
                    if (matched != Anchor.Length) continue;

                    long center = (long)((address + (ulong)i) & ~15UL) - (long)address - 1;
                    int low = (int)Math.Max(0L, center - 512);
                    int high = (int)Math.Min(count - 16L, center + 512);
                    for (int offset = low; offset <= high; offset++)
                    {
                        if (Expired(clock, timeoutSeconds)) return "SCAN_LIMIT";
                        bool printable = true;
                        for (int j = 0; j < 16; j++)
                            if (buffer[offset + j] < 0x20 || buffer[offset + j] > 0x7e)
                            { printable = false; break; }
                        if (!printable) continue;
                        if (candidates >= CandidateLimit) return "SCAN_LIMIT";
                        candidates++;
                        Buffer.BlockCopy(buffer, offset, candidate, 0, 16);
                        try
                        {
                            if (!VerifyPage(wrappedPage, candidate)) continue;
                            if (Expired(clock, timeoutSeconds)) return "SCAN_LIMIT";
                            if (!stillMatches()) return "TARGET_CHANGED";
                            try { consumer(Encoding.ASCII.GetString(candidate)); }
                            catch { return "CONSUMER_FAILED"; }
                            return "CONSUMED";
                        }
                        finally { Clear(candidate); }
                    }
                }
                return Expired(clock, timeoutSeconds) ? "SCAN_LIMIT" : null;
            }
            finally { Clear(candidate); }
        }

        private static bool IsEligible(MemoryBasicInformation region)
        {
            if (region.State != 0x1000 || region.Type != 0x20000 || (region.Protect & 0x100) != 0)
                return false;
            uint access = region.Protect & 0xff;
            return access == 0x02 || access == 0x04 || access == 0x08 ||
                access == 0x20 || access == 0x40 || access == 0x80;
        }

        private static string CheckReadableSpan(IntPtr process, ulong start, int count,
            Stopwatch clock, int timeoutSeconds)
        {
            ulong end = start + (ulong)count;
            ulong position = start;
            UIntPtr structureSize = new UIntPtr((uint)Marshal.SizeOf<MemoryBasicInformation>());
            while (position < end)
            {
                if (Expired(clock, timeoutSeconds)) return "SCAN_LIMIT";
                MemoryBasicInformation region;
                if (VirtualQueryEx(process, Pointer(position), out region, structureSize) == UIntPtr.Zero)
                    return Marshal.GetLastWin32Error() == 5 ? "ACCESS_DENIED" : "READ_FAILED";
                ulong regionStart = unchecked((ulong)region.BaseAddress.ToInt64());
                ulong size = region.RegionSize.ToUInt64();
                if (!IsEligible(region) || regionStart > position || size == 0 ||
                    regionStart > long.MaxValue || size > (ulong)long.MaxValue - regionStart)
                    return "READ_FAILED";
                ulong next = regionStart + size;
                if (next <= position) return "READ_FAILED";
                position = Math.Min(end, next);
            }
            return Expired(clock, timeoutSeconds) ? "SCAN_LIMIT" : null;
        }

        private static string CheckIdentity(IntPtr process, string expectedPath, long expectedCreation)
        {
            long creation, exit, kernel, user;
            if (!GetProcessTimes(process, out creation, out exit, out kernel, out user))
                return Marshal.GetLastWin32Error() == 5 ? "ACCESS_DENIED" : "TARGET_CHANGED";
            if (creation != expectedCreation || exit != 0) return "TARGET_CHANGED";
            var image = new StringBuilder(32768);
            uint length = (uint)image.Capacity;
            if (!QueryFullProcessImageName(process, 0, image, ref length))
                return Marshal.GetLastWin32Error() == 5 ? "ACCESS_DENIED" : "TARGET_CHANGED";
            string actualPath;
            if (!TryLocalAbsolutePath(image.ToString(), "QQ.exe", out actualPath) ||
                !string.Equals(actualPath, expectedPath, StringComparison.OrdinalIgnoreCase))
                return "TARGET_CHANGED";
            return null;
        }

        private static bool TryLocalAbsolutePath(string input, string name, out string normalized)
        {
            normalized = null;
            try
            {
                if (string.IsNullOrWhiteSpace(input) || !Path.IsPathFullyQualified(input)) return false;
                // Reject UNC, device and relative paths so input validation cannot
                // introduce a network read or a named-device operation.
                string root = Path.GetPathRoot(input);
                if (root == null || root.Length != 3 || root[1] != ':' ||
                    !string.Equals(Path.GetFileName(input), name, StringComparison.OrdinalIgnoreCase))
                    return false;
                normalized = Path.GetFullPath(input);
                return true;
            }
            catch { return false; }
        }

        private static IntPtr Pointer(ulong address) { return new IntPtr(checked((long)address)); }
        private static bool Expired(Stopwatch clock, int seconds) { return clock.Elapsed.TotalSeconds >= seconds; }

        private static void Clear(byte[] bytes)
        {
            if (bytes != null) CryptographicOperations.ZeroMemory(bytes);
            // Best effort only: GC/runtime/crypto-provider copies and the consumer's
            // immutable string cannot be promised secure erasure by managed code.
        }
    }
}
