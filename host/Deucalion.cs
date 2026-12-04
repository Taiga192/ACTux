using System.Diagnostics;
using System.Net.Sockets;
using System.Text;

class Deucalion
{
    const uint HelloChannel = 9000;
    const byte OpDebug = 0;
    const byte OpRecv = 3;
    const byte OpOption = 5;

    public volatile bool Active;
    public volatile string State = "off";
    public long Packets;
    public string LastErr = "";

    readonly string root;
    readonly int gamePid;
    readonly Action<long, byte[]> onMessage;
    readonly Action<string> note;
    int failures;

    public Deucalion(string root, int gamePid, Action<long, byte[]> onMessage, Action<string> note)
    {
        this.root = root;
        this.gamePid = gamePid;
        this.onMessage = onMessage;
        this.note = note;
    }

    public void Start()
    {
        new Thread(Loop) { IsBackground = true, Name = "deucalion" }.Start();
    }

    void Loop()
    {
        while (Directory.Exists("/proc/" + gamePid))
        {
            Process? bridge = null;
            try
            {
                bridge = StartBridge(out var port);
                Receive(port);
            }
            catch (Exception e)
            {
                LastErr = e.Message;
                note("deucalion: " + e.Message);
            }
            finally
            {
                Active = false;
                try
                {
                    if (bridge != null && !bridge.HasExited)
                        bridge.Kill();
                }
                catch { }
            }
            if (++failures >= 3 && Packets == 0)
            {
                State = "failed: " + LastErr;
                note("deucalion: giving up, using the network capture only");
                return;
            }
            State = "reconnecting";
            Thread.Sleep(5000);
        }
        State = "game closed";
    }

    static Dictionary<string, string> ProcessEnvironment(int pid)
    {
        var result = new Dictionary<string, string>();
        try
        {
            foreach (var entry in File.ReadAllText($"/proc/{pid}/environ").Split('\0'))
            {
                int equals = entry.IndexOf('=');
                if (equals > 0)
                    result[entry[..equals]] = entry[(equals + 1)..];
            }
        }
        catch { }
        return result;
    }

    static int ParentOf(int pid)
    {
        try
        {
            var stat = File.ReadAllText($"/proc/{pid}/stat");
            return int.Parse(stat[(stat.LastIndexOf(')') + 2)..].Split(' ')[1]);
        }
        catch
        {
            return 0;
        }
    }

    Dictionary<string, string> GameEnvironment()
    {
        for (int pid = gamePid, depth = 0; pid > 1 && depth < 30; pid = ParentOf(pid), depth++)
        {
            string commandLine;
            try
            {
                commandLine = File.ReadAllText($"/proc/{pid}/cmdline");
            }
            catch
            {
                break;
            }
            if (!commandLine.Contains("umu-run"))
                continue;
            var launcher = ProcessEnvironment(pid);
            if (launcher.ContainsKey("WINEPREFIX"))
                return launcher;
        }

        var own = ProcessEnvironment(gamePid);
        var rebuilt = new Dictionary<string, string>();
        if (own.TryGetValue("WINEPREFIX", out var prefix))
        {
            var trimmed = prefix.TrimEnd('/');
            rebuilt["WINEPREFIX"] = trimmed.EndsWith("/pfx") ? trimmed[..^4] : prefix;
        }
        if (own.TryGetValue("WINELOADER", out var loader) && loader.Contains("/files/bin/"))
            rebuilt["PROTONPATH"] = loader[..loader.IndexOf("/files/bin/")];
        rebuilt["PROTON_VERB"] = "runinprefix";
        rebuilt["STORE"] = "none";
        return rebuilt;
    }

    static string WindowsPath(string path) => "Z:" + path.Replace('/', '\\');

    static bool PassedToBridge(string name)
    {
        return name.StartsWith("WINE") || name.StartsWith("PROTON") || name.StartsWith("UMU") || name.StartsWith("STEAM_COMPAT")
            || name is "GAMEID" or "STORE";
    }

    Process StartBridge(out int port)
    {
        port = Settings.Val("deucalionPort", 10611);
        var exe = Path.Combine(root, "bridge", "out", "actbridge.exe");
        var dll = Path.Combine(root, "deucalion", "deucalion.dll");
        if (!File.Exists(exe))
            throw new Exception("bridge/out/actbridge.exe missing (dotnet publish bridge -c Release -o bridge/out)");
        if (!File.Exists(dll))
            throw new Exception("deucalion/deucalion.dll missing");
        var environment = GameEnvironment();
        if (!environment.ContainsKey("WINEPREFIX"))
            throw new Exception("can't find the game's Wine prefix");

        var start = new ProcessStartInfo("umu-run")
        {
            UseShellExecute = false,
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            RedirectStandardInput = true,
        };
        foreach (var name in environment.Keys.Where(PassedToBridge))
            start.Environment[name] = environment[name];
        start.Environment["WINEDEBUG"] = "-all";
        start.Environment["PROTON_LOG"] = "0";
        start.ArgumentList.Add(exe);
        start.ArgumentList.Add(WindowsPath(dll));
        start.ArgumentList.Add(port.ToString());

        State = "starting bridge";
        var log = new StreamWriter(Path.Combine(root, "logs", "bridge.log"), true) { AutoFlush = true };
        log.WriteLine($"--- {DateTime.Now:F}");
        var process = Process.Start(start)!;
        process.ErrorDataReceived += (_, e) =>
        {
            if (e.Data == null)
                return;
            lock (log)
                log.WriteLine(e.Data);
            if (e.Data.StartsWith("actbridge: "))
            {
                LastErr = e.Data[11..];
                note("bridge: " + e.Data[11..]);
            }
        };
        process.OutputDataReceived += (_, e) =>
        {
            if (e.Data != null)
            {
                lock (log)
                    log.WriteLine(e.Data);
            }
        };
        process.BeginErrorReadLine();
        process.BeginOutputReadLine();
        return process;
    }

    static TcpClient Connect(int port)
    {
        var giveUp = DateTime.Now.AddSeconds(60);
        while (true)
        {
            var client = new TcpClient();
            try
            {
                client.Connect("127.0.0.1", port);
                return client;
            }
            catch (SocketException)
            {
                client.Dispose();
                if (DateTime.Now > giveUp)
                    throw new Exception("bridge didn't start (see logs/bridge.log)");
                Thread.Sleep(500);
            }
        }
    }

    void Receive(int port)
    {
        using var client = Connect(port);
        client.NoDelay = true;
        var stream = client.GetStream();
        State = "waiting for Deucalion";

        var (op, channel, data) = ReadFrame(stream);
        if (channel != HelloChannel)
            throw new Exception("unexpected first message from Deucalion (op " + op + ")");
        note("deucalion: " + Encoding.UTF8.GetString(data));
        WriteFrame(stream, 0, HelloChannel, Encoding.UTF8.GetBytes("ACT_NATIVE"));
        WriteFrame(stream, OpOption, 2 | 4, Array.Empty<byte>());
        State = "connected";
        failures = 0;

        while (true)
        {
            (op, channel, data) = ReadFrame(stream);
            if (op == OpRecv && data.Length >= 32)
            {
                int ipcLength = data.Length - 16;
                var message = new byte[16 + ipcLength];
                BitConverter.TryWriteBytes(message.AsSpan(0), 16 + ipcLength);
                Buffer.BlockCopy(data, 0, message, 4, 8);
                message[12] = 3;
                Buffer.BlockCopy(data, 16, message, 16, ipcLength);
                Active = true;
                Packets++;
                onMessage(BitConverter.ToInt64(data, 8), message);
            }
            else if (op == OpDebug)
            {
                note("deucalion: " + Encoding.UTF8.GetString(data));
            }
        }
    }

    static (byte Op, uint Channel, byte[] Data) ReadFrame(Stream stream)
    {
        var header = new byte[9];
        stream.ReadExactly(header);
        int length = BitConverter.ToInt32(header, 0);
        if (length < 9 || length > 1 << 24)
            throw new Exception("bad frame length " + length);
        var data = new byte[length - 9];
        stream.ReadExactly(data);
        return (header[4], BitConverter.ToUInt32(header, 5), data);
    }

    static void WriteFrame(Stream stream, byte op, uint channel, byte[] data)
    {
        var frame = new byte[9 + data.Length];
        BitConverter.TryWriteBytes(frame.AsSpan(0), frame.Length);
        frame[4] = op;
        BitConverter.TryWriteBytes(frame.AsSpan(5), channel);
        data.CopyTo(frame, 9);
        stream.Write(frame);
        stream.Flush();
    }
}
