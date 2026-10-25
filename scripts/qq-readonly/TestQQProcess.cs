// Synthetic test process, compiled ONLY into a fresh fixture directory as
// QQ.exe. No QQ client code, account, database, network or injection is used.
using System;
using System.Runtime.InteropServices;
using System.Text;

internal static class TestQQProcess
{
    private static void Main()
    {
        IntPtr allocation = Marshal.AllocHGlobal(16384);
        try
        {
            long aligned = (allocation.ToInt64() + 15L) & ~15L;
            byte[] buffer = new byte[4096];
            byte[] marker = { 9, 72, 77, 65, 67, 95, 83, 72, 65, 49 };
            Buffer.BlockCopy(marker, 0, buffer, 513, marker.Length);
            byte[] key = Encoding.ASCII.GetBytes("SynthKey12345678");
            Buffer.BlockCopy(key, 0, buffer, 640, key.Length);
            Marshal.Copy(buffer, 0, new IntPtr(aligned), buffer.Length);
            Console.WriteLine("SYNTHETIC_READY");
            Console.Out.Flush();
            Console.ReadLine();
            Array.Clear(buffer, 0, buffer.Length);
            Marshal.Copy(buffer, 0, new IntPtr(aligned), buffer.Length);
            Array.Clear(key, 0, key.Length);
        }
        finally { Marshal.FreeHGlobal(allocation); }
    }
}
