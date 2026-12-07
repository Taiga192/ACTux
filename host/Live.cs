using System.Diagnostics;
using System.Reflection;
using FFXIV_ACT_Plugin.Common;
using FFXIV_ACT_Plugin.Common.Models;
using FFXIV_ACT_Plugin.Config;
using FFXIV_ACT_Plugin.Logfile;
using FFXIV_ACT_Plugin.Memory;
using FFXIV_ACT_Plugin.Memory.MemoryProcessors;
using FFXIV_ACT_Plugin.Memory.MemoryReader;
using FFXIV_ACT_Plugin.Network;
using Machina.FFXIV;
using Machina.FFXIV.Oodle;
using Newtonsoft.Json.Linq;

class Flow
{
    public uint Next;
    public bool Broken;
    public bool Inbound;
    public readonly SortedDictionary<uint, byte[]> OutOfOrder = new();
    public readonly FFXIVBundleDecoder Decoder = new();
}

static class Live
{
    public static string? Replay;

    public static int Run(Mini di, ISettingsMediator settings, Game game, string root)
    {
        return new LiveSession(di, settings, game, root, Replay).Run();
    }
}

class LiveSession
{
    const int FirstGamePort = 54992;
    const int LastGamePort = 55551;

    readonly Mini di;
    readonly ISettingsMediator settings;
    readonly Game game;
    readonly string root;
    readonly string? replay;

    readonly object packetLock = new();
    readonly Dictionary<string, Flow> flows = new();
    readonly SortedDictionary<int, int> opcodeCounts = new();
    readonly HashSet<string> reportedErrors = new();
    int messages, handled, errors, skipped, keyPackets, packetNumber;
    string lastError = "";
    volatile bool endOfCapture;

    Out output = null!;
    PacketHandlerMediator packets = null!;
    Unscrambler.Constants.VersionConstants versionConstants = null!;
    Unscrambler.Derivation.IKeyGenerator keys = null!;
    Unscrambler.Unscramble.IUnscrambler unscrambler = null!;
    StreamWriter status = null!;
    Engine engine = null!;
    Server server = null!;
    Bridge bridge = null!;
    Extra extra = null!;
    Deucalion? deucalion;
    ExtraMemory? extraMemory;
    GaugeMem? jobGauge;
    Process? dumpcap;
    FileStream? recording;
    int midJoin = -1;

    public LiveSession(Mini di, ISettingsMediator settings, Game game, string root, string? replay)
    {
        this.di = di;
        this.settings = settings;
        this.game = game;
        this.root = root;
        this.replay = replay;
    }

    T Get<T>() => (T)di.GetService(typeof(T))!;

    static bool IsGamePort(int port) => port >= FirstGamePort && port <= LastGamePort;

    public int Run()
    {
        Check.Resolvers(root);
        var (opcodes, opcodeSource) = Check.Opcodes(root, game.Version);
        if (opcodes == null)
        {
            Console.WriteLine("NOT READY: " + opcodeSource + "\nRun actux/update.py to look for updates.");
            return 3;
        }
        Console.WriteLine("opcodes: " + opcodeSource);

        var oodleError = Check.OodleTest(game.File, out var oodle);
        if (oodleError != null)
        {
            Console.WriteLine("NOT READY: " + oodleError);
            return 3;
        }
        Console.WriteLine("oodle self-test: OK");
        UseOodle(oodle);

        output = (Out)di.GetService(typeof(ILogOutput))!;
        output.ProcessLine(game.Pid);
        packets = (PacketHandlerMediator)di.GetService(typeof(PacketHandlerMediator))!;
        versionConstants = Unscrambler.Constants.VersionConstants.ForGameVersion(game.Version);
        keys = Unscrambler.KeyGeneratorFactory.ForGameVersion(game.Version);
        unscrambler = Unscrambler.UnscramblerFactory.ForGameVersion(game.Version);
        Directory.CreateDirectory(root + "/logs");
        status = new StreamWriter(root + (replay == null ? "/logs/status.log" : "/logs/status_replay.log")) { AutoFlush = true };

        var region = Plugin.SetMember(settings.DataCollectionSettings, "RegionID", "Global");
        Console.WriteLine($"setting RegionID ({region.GetType().Name}) = {region}");
        LoadPacketHandlers();

        StartOverlayServer();
        extra = new Extra(output, opcodes, root, game.Version);
        if (replay != null && int.TryParse(Environment.GetEnvironmentVariable("ACT_MIDJOIN"), out var joinAt))
            midJoin = joinAt;
        StartCapture();
        if (replay == null && Settings.Val("source", "auto") != "network")
        {
            deucalion = new Deucalion(root, game.Pid, OnDeucalionPacket, note => status.WriteLine($"{DateTime.Now:T} {note}"));
            deucalion.Start();
            Console.WriteLine("deucalion: starting (packet source: game, works mid-session)");
        }
        new Thread(ReadCapture) { IsBackground = true }.Start();

        ConnectMemory();
        if (replay == null)
            StartMemoryReaders();

        Console.WriteLine("running. Log out to the title screen and back in (teleporting does NOT reconnect), then hit a target. Ctrl+C stops.");
        return MainLoop();
    }

    static void UseOodle(Oodle oodle)
    {
        var tcp = Enum.GetValues<OodleImplementation>().First(x => x.ToString().Contains("Tcp", StringComparison.OrdinalIgnoreCase));
        foreach (var field in typeof(OodleFactory).GetFields((BindingFlags)60))
        {
            if (field.FieldType == typeof(IOodleNative))
                field.SetValue(null, oodle);
            else if (field.FieldType == typeof(OodleImplementation))
                field.SetValue(null, tcp);
        }
    }

    void LoadPacketHandlers()
    {
        try
        {
            packets.LoadPacketHandlers();
            Console.WriteLine("packet handlers loaded");
        }
        catch (Exception e)
        {
            var inner = e;
            while (inner.InnerException != null)
                inner = inner.InnerException;
            Console.WriteLine("handlers: " + inner);
        }
    }

    void StartOverlayServer()
    {
        engine = ((EngineWrap)di.GetService(typeof(IActWrapper))!).E;
        if (replay == null)
        {
            var historyFile = Path.Combine(root, "logs", "encounters.jsonl");
            var historyLock = new object();
            engine.OnEnded = data =>
            {
                lock (historyLock)
                    File.AppendAllText(historyFile, data.ToString(Newtonsoft.Json.Formatting.None) + "\n");
            };
        }
        var port = Settings.Port();
        engine.IdleSec = Settings.Val("encounterTimeout", 6.0);
        if (replay == null)
            Settings.Cleanup(root);
        var cactbotUser = Environment.GetEnvironmentVariable("ACT_CACTBOT_USER") ?? Path.Combine(root, "state", "cactbot_user");
        server = new Server(engine, root, port, cactbotUser);
        server.Start();
        bridge = new Bridge(engine, server, Plugin.BuildParser(di, false));
        foreach (var (time, line) in output.Early())
            bridge.Push(time, line);
        output.Sink = bridge.Push;
    }

    void StartCapture()
    {
        if (replay == null)
        {
            var start = new ProcessStartInfo("dumpcap") { RedirectStandardOutput = true, RedirectStandardError = true };
            foreach (var arg in new[] { "-q", "-i", "any", "-P", "-w", "-", "-f", $"tcp portrange {FirstGamePort}-{LastGamePort}" })
                start.ArgumentList.Add(arg);
            dumpcap = Process.Start(start)!;
            dumpcap.ErrorDataReceived += (_, _) => { };
            dumpcap.BeginErrorReadLine();
        }
        if (replay == null && Settings.Val("recording", true))
        {
            var file = Path.Combine(Settings.LogFolder(root), $"capture_{DateTime.Now:yyyyMMdd_HHmmss}.pcap");
            recording = new FileStream(file, new FileStreamOptions
            {
                Mode = FileMode.CreateNew,
                Access = FileAccess.Write,
                Share = FileShare.Read,
                UnixCreateMode = UnixFileMode.UserRead | UnixFileMode.UserWrite,
            });
        }
        AppDomain.CurrentDomain.ProcessExit += (_, _) => StopDumpcap();
        Console.CancelKeyPress += (_, _) => StopDumpcap();
    }

    void StopDumpcap()
    {
        try
        {
            dumpcap?.Kill();
        }
        catch { }
    }

    void Error(Exception e)
    {
        if (reportedErrors.Count < 30 && reportedErrors.Add(e.ToString()))
            status.WriteLine("ERR " + e);
        var inner = e;
        while (inner.InnerException != null)
            inner = inner.InnerException;
        errors++;
        lastError = inner.GetType().Name + ": " + inner.Message;
    }

    void OnDeucalionPacket(long time, byte[] message)
    {
        lock (packetLock)
        {
            try
            {
                if (packets.ProcessPacket(time, message))
                    handled++;
            }
            catch (Exception e)
            {
                Error(e);
            }
            try
            {
                extra.Packet(time, message);
            }
            catch (Exception e)
            {
                Error(e);
            }
        }
    }

    void Feed(Flow flow, byte[] data)
    {
        try
        {
            flow.Decoder.StoreData(data);
            Tuple<long, byte[]>? message;
            while ((message = flow.Decoder.GetNextFFXIVMessage()) != null)
            {
                messages++;
                var bytes = message.Item2;
                if (bytes.Length < 32 || BitConverter.ToUInt16(bytes, 12) != 3)
                    continue;
                if (flow.Inbound)
                    HandleInbound(message.Item1, bytes);
            }
        }
        catch (Exception e)
        {
            Error(e);
            flow.Broken = true;
        }
    }

    void HandleInbound(long time, byte[] message)
    {
        int opcode = BitConverter.ToUInt16(message, 18);
        opcodeCounts[opcode] = opcodeCounts.GetValueOrDefault(opcode) + 1;
        try
        {
            var ipc = message.AsSpan(16);
            if (opcode == versionConstants.UnknownObfuscationInitOpcode && ipc.Length >= 32)
            {
                keys.GenerateFromUnknownInitializer(ipc);
                keyPackets++;
                status.WriteLine($"{DateTime.Now:T} key packet len {message.Length} obfuscation={keys.ObfuscationEnabled}");
            }
            else if (keys.ObfuscationEnabled)
            {
                unscrambler.Unscramble(ipc, keys.Keys[0], keys.Keys[1], keys.Keys[2], keys.GetOpcodeBasedKey(opcode));
            }
            if (deucalion is { Active: true })
                return;
            lock (packetLock)
            {
                if (packets.ProcessPacket(time, message))
                    handled++;
                extra.Packet(time, message);
            }
        }
        catch (Exception e)
        {
            Error(e);
        }
    }

    static bool IsBundleStart(byte[] packet, int at)
    {
        bool magic = packet[at] == 0x52 && packet[at + 1] == 0x52 && packet[at + 2] == 0xA0 && packet[at + 3] == 0x41;
        bool zero = packet.AsSpan(at, 16).IndexOfAnyExcept((byte)0) < 0;
        if (!magic && !zero)
            return false;
        uint size = BitConverter.ToUInt32(packet, at + 24);
        return size >= 40 && size < 0x100000;
    }

    void ReadCapture()
    {
        Stream input = replay != null ? File.OpenRead(replay) : dumpcap!.StandardOutput.BaseStream;
        var fileHeader = new byte[24];
        input.ReadExactly(fileHeader);
        recording?.Write(fileHeader);
        int linkType = BitConverter.ToInt32(fileHeader, 20);
        int ipOffset = linkType switch
        {
            113 => 16,
            276 => 20,
            1 => 14,
            _ => 0,
        };

        var recordHeader = new byte[16];
        while (true)
        {
            if (input.ReadAtLeast(recordHeader, 16, false) < 16)
            {
                endOfCapture = true;
                break;
            }
            var packet = new byte[BitConverter.ToInt32(recordHeader, 8)];
            input.ReadExactly(packet);
            if (recording != null)
            {
                recording.Write(recordHeader);
                recording.Write(packet);
                recording.Flush();
            }
            HandleTcp(packet, ipOffset);
        }
    }

    void HandleTcp(byte[] p, int ip)
    {
        if (p.Length < ip + 40 || p[ip] >> 4 != 4)
            return;
        int ipHeaderLength = (p[ip] & 15) * 4;
        int totalLength = p[ip + 2] << 8 | p[ip + 3];
        int tcp = ip + ipHeaderLength;
        int sourcePort = p[tcp] << 8 | p[tcp + 1];
        int destinationPort = p[tcp + 2] << 8 | p[tcp + 3];
        uint sequence = (uint)(p[tcp + 4] << 24 | p[tcp + 5] << 16 | p[tcp + 6] << 8 | p[tcp + 7]);
        int tcpHeaderLength = (p[tcp + 12] >> 4) * 4;
        int flags = p[tcp + 13];
        int length = Math.Min(totalLength - ipHeaderLength - tcpHeaderLength, p.Length - tcp - tcpHeaderLength);
        bool syn = (flags & 2) != 0;
        bool inbound = IsGamePort(sourcePort);
        var key = $"{Convert.ToHexString(p, ip + 12, 8)}:{sourcePort}:{destinationPort}";

        if (midJoin >= 0)
        {
            packetNumber++;
            if (packetNumber < midJoin || syn)
                return;
            int payload = tcp + tcpHeaderLength;
            if (!flows.ContainsKey(key) && length >= 40 && IsBundleStart(p, payload))
            {
                flows[key] = new Flow { Next = sequence, Inbound = inbound };
                Console.WriteLine($"joined mid-stream at packet {packetNumber} ({(inbound ? "server->you" : "you->server")})");
            }
        }

        if (syn)
        {
            flows[key] = new Flow { Next = sequence + 1, Inbound = inbound };
            Console.WriteLine($"new connection seen ({(inbound ? "server->you" : "you->server")})");
            return;
        }
        if (length <= 0)
            return;
        if (!flows.TryGetValue(key, out var flow) || flow.Broken)
        {
            skipped++;
            return;
        }

        int ahead = (int)(sequence - flow.Next);
        var data = p.AsSpan(tcp + tcpHeaderLength, length).ToArray();
        if (ahead > 0)
        {
            flow.OutOfOrder[sequence] = data;
            return;
        }
        if (ahead < 0)
        {
            if (-ahead >= length)
                return;
            data = data[(-ahead)..];
        }
        flow.Next += (uint)data.Length;
        Feed(flow, data);
        FeedWaitingSegments(flow);
    }

    void FeedWaitingSegments(Flow flow)
    {
        while (flow.OutOfOrder.Count > 0)
        {
            var next = flow.OutOfOrder.Keys.FirstOrDefault(x => (int)(x - flow.Next) <= 0, uint.MaxValue);
            if (!flow.OutOfOrder.Remove(next, out var data))
                break;
            int overlap = (int)(flow.Next - next);
            if (overlap >= data.Length)
                continue;
            data = data[overlap..];
            flow.Next += (uint)data.Length;
            Feed(flow, data);
        }
    }

    ICombatantManager combatants = null!;
    IZoneMapProcessor zones = null!;

    List<Combatant> AllCombatants()
    {
        lock (combatants.CombatantLock)
            return combatants.Combatants.Where(x => x != null && x.ID != 0).ToList();
    }

    static JObject CombatantJson(Combatant c)
    {
        return new JObject
        {
            ["ID"] = c.ID,
            ["OwnerID"] = c.OwnerID,
            ["Name"] = c.Name,
            ["Job"] = c.Job,
            ["Level"] = c.Level,
            ["CurrentHP"] = c.CurrentHP,
            ["MaxHP"] = c.MaxHP,
            ["CurrentMP"] = c.CurrentMP,
            ["MaxMP"] = c.MaxMP,
            ["CurrentGP"] = c.CurrentGP,
            ["MaxGP"] = c.MaxGP,
            ["CurrentCP"] = c.CurrentCP,
            ["MaxCP"] = c.MaxCP,
            ["PosX"] = c.PosX,
            ["PosY"] = c.PosY,
            ["PosZ"] = c.PosZ,
            ["Heading"] = c.Heading,
            ["BNpcID"] = c.BNpcID,
            ["BNpcNameID"] = c.BNpcNameID,
            ["WorldID"] = c.WorldID,
            ["CurrentWorldID"] = c.CurrentWorldID,
            ["WorldName"] = c.WorldName,
            ["TargetID"] = c.TargetID,
            ["EffectiveDistance"] = c.EffectiveDistance,
            ["IsCasting1"] = c.IsCasting ? 1 : 0,
            ["CastBuffID"] = c.CastBuffID,
            ["CastTargetID"] = c.CastTargetID,
            ["CastDurationCurrent"] = c.CastDurationCurrent,
            ["CastDurationMax"] = c.CastDurationMax,
            ["Type"] = c.type,
            ["PartyType"] = (int)c.PartyType,
        };
    }

    JObject? SelfFromMemory()
    {
        if (engine.MyId == "")
            return null;
        var id = Convert.ToUInt32(engine.MyId, 16);
        var me = AllCombatants().FirstOrDefault(x => x.ID == id);
        if (me == null)
            return null;
        var raw = jobGauge?.ReadRaw();
        return Bridge.PlayerJson(me.ID, me.Level, me.Name, Bridge.JobName(me.Job), me.CurrentHP, me.MaxHP, me.CurrentMP, me.MaxMP,
            me.PosX, me.PosY, me.PosZ, me.Heading, JobDetail.From(me.Job, raw), JobDetail.DebugText(raw));
    }

    void ConnectMemory()
    {
        combatants = Get<ICombatantManager>();
        zones = Get<IZoneMapProcessor>();
        server.Combatants = () => AllCombatants().Select(CombatantJson).ToList();
        server.Game = () => Directory.Exists("/proc/" + game.Pid);
        bridge.Self = SelfFromMemory;
    }

    void StartMemoryReaders()
    {
        var scanner = Get<IScanMemory>();
        if ((scanner.ScanThread.ThreadState & System.Threading.ThreadState.Unstarted) != 0)
            scanner.ScanThread.Start(new CancellationTokenSource().Token);
        Console.WriteLine("scan thread: " + scanner.ScanThread.ThreadState);

        var memory = Get<IReadMemory>();
        var mobArray = Get<ISignatureManager>().Read(SignatureType.MobArray);
        extraMemory = new ExtraMemory(output, memory, mobArray, game.Base, game.Size, game.File, () => engine.InCombat, () => DateTime.Now);
        extraMemory.Start();
        bridge.Game = () => extraMemory.InGame;

        try
        {
            var gauge = new GaugeMem(memory, game.Base, game.File);
            jobGauge = gauge;
            StartPoller("jobgauge", 50, () =>
            {
                if (server.Has("JobGaugeChanged") && gauge.Poll() is { } changed)
                    server.Emit(changed);
            });
        }
        catch (Exception e)
        {
            Console.WriteLine("job gauge: " + e.Message);
        }

        try
        {
            var contentFinder = new CfSettings(memory, game.Base, game.File);
            output.AfterZone += (id, name) =>
            {
                if (contentFinder.Line(id, name) is { } line)
                    output.WriteRaw(265, DateTime.Now, line);
            };
            if (output.LastZone is { } zone && contentFinder.Line(zone.Id, zone.Name) is { } first)
                output.WriteRaw(265, DateTime.Now, first);
        }
        catch (Exception e)
        {
            Console.WriteLine("content finder settings: " + e.Message);
        }

        try
        {
            var enmity = new EnmityMem(memory, mobArray, game.Base, game.File);
            StartPoller("enmity", 100, () =>
            {
                bool target = server.Has("EnmityTargetData");
                bool aggro = server.Has("EnmityAggroList");
                bool targetable = server.Has("TargetableEnemies");
                if (!target && !aggro && !targetable)
                    return;
                var all = enmity.All();
                if (target)
                    server.Emit(enmity.TargetData(all));
                if (aggro)
                    server.Emit(enmity.AggroList(all));
                if (targetable)
                    server.Emit(enmity.Targetable(all));
            });
        }
        catch (Exception e)
        {
            Console.WriteLine("enmity/target: " + e.Message);
        }
    }

    void StartPoller(string name, int intervalMs, Action poll)
    {
        new Thread(() =>
        {
            while (true)
            {
                Thread.Sleep(intervalMs);
                try
                {
                    poll();
                }
                catch (Exception e)
                {
                    Error(e);
                }
            }
        }) { IsBackground = true, Name = name }.Start();
    }

    int MainLoop()
    {
        long tick = 0;
        while (Directory.Exists("/proc/" + game.Pid))
        {
            Thread.Sleep(100);
            tick++;
            if (endOfCapture && replay != null && tick > 20)
                tick = 300;
            if (tick % 10 == 0)
                UpdateParty();
            if (tick % 50 == 0)
            {
                WriteStatus(tick);
                if (endOfCapture && replay != null)
                    return 0;
            }
        }
        return 0;
    }

    void UpdateParty()
    {
        try
        {
            var all = AllCombatants();
            var party = all.Where(c => c.PartyType == PartyType.Party).Select(c => c.Name);
            var alliance = all.Where(c => c.PartyType != PartyType.None).Select(c => c.Name);
            engine.SetMemParty(party, alliance);
        }
        catch (Exception e)
        {
            Error(e);
        }
    }

    void WriteStatus(long tick)
    {
        var counts = string.Join(" ", output.Counts.Select(k => k.Key + "=" + k.Value));
        var meter = string.Join(" ", output.Dmg.Select(k => k.Key + ":" + k.Value));
        var topOpcodes = string.Join(" ", opcodeCounts.OrderByDescending(k => k.Value).Take(20).Select(k => $"{k.Key:X}x{k.Value}"));
        var deucalionState = deucalion == null ? "off" : deucalion.Active ? "on" : "off";
        status.WriteLine($"{DateTime.Now:T} overlays {server.Clients} bridged {bridge.Lines} berr {bridge.Errors} {bridge.LastErr} " +
            $"pend {bridge.Pending} enc {engine.History.Count} xerr {extra.Errors} {extra.LastErr}{extraMemory?.LastErr} " +
            $"deu {deucalionState} deupk {deucalion?.Packets ?? 0} keypkts {keyPackets} obf {keys.ObfuscationEnabled} " +
            $"flows {flows.Count} broken {flows.Values.Count(x => x.Broken)} msgs {messages} handled {handled} errors {errors} " +
            $"lines {output.Total} | {counts} | {meter} | ops {topOpcodes}");

        Console.WriteLine($"{DateTime.Now:T} zone {zones.ZoneID} combatants {AllCombatants().Count} | flows {flows.Count} skipped {skipped} " +
            $"messages {messages} handled {handled} errors {errors} {lastError} | lines {output.Total}");
        if (output.Counts.Count > 0)
            Console.WriteLine("   " + counts);
        if (output.Dmg.Count > 0)
        {
            var seconds = Math.Max(1, (output.Last - output.First).TotalSeconds);
            var top = output.Dmg.OrderByDescending(k => k.Value).Take(8).Select(k => $"{k.Key}: {k.Value / seconds:N0} dps ({k.Value:N0})");
            Console.WriteLine("   METER " + string.Join(" | ", top));
        }
        if (tick % 300 == 0)
            Console.WriteLine("   opcodes " + string.Join(" ", opcodeCounts.OrderByDescending(k => k.Value).Take(15).Select(k => $"{k.Key:X}x{k.Value}")));
    }
}
