// Anti-AFK follows the idea of NightmareXIV/AntiAfkKick (AGPL); this is an independent implementation.
using System.Diagnostics;
using System.IO.Pipes;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;

static class Bridge
{
    const string Usage = "usage: actbridge.exe <deucalion.dll> <port> | actbridge.exe afk <heartbeat file> [seconds]";

    static void Log(string message)
    {
        Console.Error.WriteLine("actbridge: " + message);
        Console.Error.Flush();
    }

    static int Main(string[] args)
    {
        if (args.Length >= 2 && args[0] == "afk")
        {
            int interval = args.Length > 2 && int.TryParse(args[2], out var seconds) ? Math.Max(30, seconds) : 120;
            return Afk(args[1], interval);
        }
        if (args.Length < 2 || !int.TryParse(args[1], out var port))
        {
            Log(Usage);
            return 1;
        }
        return Relay(Path.GetFullPath(args[0]), port);
    }

    static int Relay(string dll, int port)
    {
        if (!File.Exists(dll))
        {
            Log("not found: " + dll);
            return 1;
        }
        var game = Process.GetProcessesByName("ffxiv_dx11").FirstOrDefault();
        if (game == null)
        {
            Log("game not running");
            return 2;
        }
        var pipeName = $"deucalion-{game.Id}";
        Log($"game pid {game.Id} (Windows), pipe {pipeName}");

        var listener = new TcpListener(IPAddress.Loopback, port);
        listener.Start();
        Log($"waiting for the host on 127.0.0.1:{port}");
        using var client = listener.AcceptTcpClient();
        listener.Stop();
        client.NoDelay = true;

        var pipe = new NamedPipeClientStream(".", pipeName, PipeDirection.InOut, PipeOptions.Asynchronous);
        try
        {
            pipe.Connect(1000);
            Log("Deucalion already loaded");
        }
        catch (TimeoutException)
        {
            Log("loading Deucalion into the game");
            var error = Inject(game.Id, dll);
            if (error != null)
            {
                Log("injection failed: " + error);
                return 3;
            }
            try
            {
                pipe.Connect(20000);
            }
            catch (TimeoutException)
            {
                Log("Deucalion loaded but its pipe never appeared (signatures don't match this patch?)");
                return 4;
            }
        }

        Log("connected to Deucalion");
        using var network = client.GetStream();
        var toHost = pipe.CopyToAsync(network);
        var toGame = network.CopyToAsync(pipe);
        Task.WaitAny(toHost, toGame);
        Log("connection closed");
        return 0;
    }

    static bool HeartbeatStale(string file)
    {
        try
        {
            return !File.Exists(file) || DateTime.UtcNow - File.GetLastWriteTimeUtc(file) > TimeSpan.FromSeconds(20);
        }
        catch (IOException)
        {
            return false;
        }
    }

    static int Afk(string heartbeat, int interval)
    {
        const uint WM_KEYDOWN = 0x100, WM_KEYUP = 0x101, SMTO_ABORTIFHUNG = 2;
        const int VK_LCONTROL = 0xA2;

        Log($"anti-AFK on: Left Ctrl every {interval} s while the game is unfocused or idle");
        ulong nextPress = 0;
        string lastReport = "";
        while (true)
        {
            Thread.Sleep(2000);
            if (HeartbeatStale(heartbeat))
            {
                Log("anti-AFK off");
                return 0;
            }
            if (Process.GetProcessesByName("ffxiv_dx11").Length == 0)
            {
                Log("game closed");
                return 0;
            }
            if (GetTickCount64() < nextPress)
                continue;
            nextPress = GetTickCount64() + (ulong)interval * 1000;

            var foreground = GetForegroundWindow();
            var input = new LASTINPUTINFO { cbSize = (uint)Marshal.SizeOf<LASTINPUTINFO>() };
            uint idle = GetLastInputInfo(ref input) ? (uint)Environment.TickCount - input.dwTime : uint.MaxValue;
            int windows = 0;
            for (var window = FindWindowExW(IntPtr.Zero, IntPtr.Zero, "FFXIVGAME", null);
                 window != IntPtr.Zero;
                 window = FindWindowExW(IntPtr.Zero, window, "FFXIVGAME", null))
            {
                windows++;
                if (foreground == window && idle < 60000)
                {
                    if (lastReport != "playing")
                        Log("you're playing (game focused, idle " + idle / 1000 + " s): no press");
                    lastReport = "playing";
                    continue;
                }
                lastReport = "";
                SendMessageTimeoutW(window, WM_KEYDOWN, VK_LCONTROL, 0, SMTO_ABORTIFHUNG, 1000, out _);
                Thread.Sleep(200);
                SendMessageTimeoutW(window, WM_KEYUP, VK_LCONTROL, 0, SMTO_ABORTIFHUNG, 1000, out _);
                var focus = foreground == window ? "focused" : "not focused";
                var idleText = idle == uint.MaxValue ? "?" : (idle / 1000).ToString();
                Log($"pressed Left Ctrl in the game ({focus}, idle {idleText} s)");
            }
            if (windows == 0 && lastReport != "none")
            {
                Log("no game window found yet (character select and the queue count, the launcher doesn't)");
                lastReport = "none";
            }
        }
    }

    static string? Inject(int pid, string dll)
    {
        const uint PROCESS_ALL_ACCESS = 0x1F0FFF, MEM_COMMIT = 0x1000, MEM_RESERVE = 0x2000, MEM_RELEASE = 0x8000, PAGE_READWRITE = 4;
        var process = OpenProcess(PROCESS_ALL_ACCESS, false, pid);
        if (process == IntPtr.Zero)
            return "OpenProcess " + Marshal.GetLastWin32Error();
        try
        {
            var path = Encoding.Unicode.GetBytes(dll + "\0");
            var remote = VirtualAllocEx(process, IntPtr.Zero, (nuint)path.Length, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
            if (remote == IntPtr.Zero)
                return "VirtualAllocEx " + Marshal.GetLastWin32Error();
            try
            {
                if (!WriteProcessMemory(process, remote, path, (nuint)path.Length, out _))
                    return "WriteProcessMemory " + Marshal.GetLastWin32Error();
                var loadLibrary = GetProcAddress(GetModuleHandleW("kernel32.dll"), "LoadLibraryW");
                var thread = CreateRemoteThread(process, IntPtr.Zero, 0, loadLibrary, remote, 0, out _);
                if (thread == IntPtr.Zero)
                    return "CreateRemoteThread " + Marshal.GetLastWin32Error();
                WaitForSingleObject(thread, 30000);
                GetExitCodeThread(thread, out var module);
                CloseHandle(thread);
                return module == 0 ? "LoadLibraryW returned NULL (missing dependency?)" : null;
            }
            finally
            {
                VirtualFreeEx(process, remote, 0, MEM_RELEASE);
            }
        }
        finally
        {
            CloseHandle(process);
        }
    }

    struct LASTINPUTINFO
    {
        public uint cbSize;
        public uint dwTime;
    }

    [DllImport("user32")] static extern bool GetLastInputInfo(ref LASTINPUTINFO info);
    [DllImport("user32")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32", CharSet = CharSet.Unicode)] static extern IntPtr FindWindowExW(IntPtr parent, IntPtr after, string className, string? title);
    [DllImport("user32")] static extern IntPtr SendMessageTimeoutW(IntPtr window, uint message, nint wParam, nint lParam, uint flags, uint timeout, out nint result);
    [DllImport("kernel32")] static extern ulong GetTickCount64();
    [DllImport("kernel32", SetLastError = true)] static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32", SetLastError = true)] static extern IntPtr VirtualAllocEx(IntPtr process, IntPtr address, nuint size, uint type, uint protect);
    [DllImport("kernel32", SetLastError = true)] static extern bool VirtualFreeEx(IntPtr process, IntPtr address, nuint size, uint type);
    [DllImport("kernel32", SetLastError = true)] static extern bool WriteProcessMemory(IntPtr process, IntPtr address, byte[] buffer, nuint size, out nuint written);
    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)] static extern IntPtr GetModuleHandleW(string name);
    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Ansi)] static extern IntPtr GetProcAddress(IntPtr module, string name);
    [DllImport("kernel32", SetLastError = true)] static extern IntPtr CreateRemoteThread(IntPtr process, IntPtr attributes, nuint stack, IntPtr start, IntPtr parameter, uint flags, out uint id);
    [DllImport("kernel32", SetLastError = true)] static extern uint WaitForSingleObject(IntPtr handle, uint timeout);
    [DllImport("kernel32", SetLastError = true)] static extern bool GetExitCodeThread(IntPtr thread, out uint code);
    [DllImport("kernel32", SetLastError = true)] static extern bool CloseHandle(IntPtr handle);
}
