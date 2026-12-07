using System.Collections.Concurrent;
using System.Diagnostics;
using System.Net;
using System.Net.WebSockets;
using System.Text;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

class Client
{
    public WebSocket Socket = null!;
    public bool Legacy;
    public readonly HashSet<string> Subscriptions = new();
    public readonly BlockingCollection<string> Outbox = new(5000);

    public void Send(string message)
    {
        if (Outbox.TryAdd(message))
            return;
        try
        {
            Socket.Abort();
        }
        catch { }
    }
}

class Server
{
    static readonly bool LogCalls = Environment.GetEnvironmentVariable("ACT_DEBUG") != null;

    static readonly HashSet<string> KnownEvents = new()
    {
        "CombatData", "LogLine", "ImportedLogLines", "ChangeZone", "ChangeMap", "ChangePrimaryPlayer", "OnlineStatusChanged",
        "PartyChanged", "JobGaugeChanged", "BroadcastMessage", "FileChanged", "EnmityTargetData", "EnmityAggroList", "TargetData",
        "TargetableEnemies", "InCombat", "onForceReload", "onGameExistsEvent", "onGameActiveChangedEvent", "onLogEvent",
        "onImportLogEvent", "onInCombatChangedEvent", "onZoneChangedEvent", "onPlayerDied", "onPlayerChangedEvent", "onUserFileChanged",
    };

    static readonly HashSet<string> CachedEvents = new()
    {
        "ChangeZone", "ChangeMap", "ChangePrimaryPlayer", "OnlineStatusChanged", "PartyChanged", "JobGaugeChanged", "InCombat",
    };

    const string DefaultOrigins =
        "# websites allowed to connect; one per line\n" +
        "https://overlayplugin.github.io\n" +
        "http://proxy.iinact.com\n" +
        "https://proxy.iinact.com\n" +
        "file://\n" +
        "null\n";

    readonly HttpListener listener = new();
    readonly ConcurrentDictionary<Client, byte> clients = new();
    readonly Engine engine;
    readonly string root;
    readonly string userDir;
    readonly string dataFile;
    readonly string originsFile;
    readonly Dictionary<string, JObject> lastEvents = new();
    readonly HashSet<string> reportedUnknown = new();
    readonly object originsLock = new();
    JObject data = new();
    DateTime originsVersion;
    HashSet<string> origins = new();

    readonly object sayLock = new();
    readonly BlockingCollection<(DateTime Queued, string[] Args)> speech = new(50);
    DateTime lastSay;
    int speechThreadStarted;

    public readonly int Port;
    public Func<List<JObject>> Combatants = () => new();
    public Func<bool> Game = () => true;
    public volatile bool ResetState;

    public Server(Engine engine, string root, int port, string userDir)
    {
        this.engine = engine;
        this.root = root;
        this.userDir = userDir;
        Port = port;
        dataFile = root + "/state/overlay-data.json";
        Directory.CreateDirectory(root + "/state");
        if (File.Exists(dataFile))
            data = JObject.Parse(File.ReadAllText(dataFile));
        originsFile = root + "/state/allowed-origins.txt";
        if (!File.Exists(originsFile))
            File.WriteAllText(originsFile, DefaultOrigins);
    }

    public string Root => root;

    public int Clients => clients.Count;

    HashSet<string> Origins()
    {
        lock (originsLock)
        {
            try
            {
                var modified = File.GetLastWriteTimeUtc(originsFile);
                if (modified != originsVersion)
                {
                    origins = File.ReadAllLines(originsFile)
                        .Select(x => x.Trim())
                        .Where(x => x.Length > 0 && x[0] != '#')
                        .ToHashSet();
                    originsVersion = modified;
                }
            }
            catch { }
            return origins;
        }
    }

    static bool IsLocalOrigin(string origin, string prefix)
    {
        return origin.StartsWith(prefix) && (origin.Length == prefix.Length || origin[prefix.Length] == ':');
    }

    bool OriginAllowed(string? origin)
    {
        if (string.IsNullOrEmpty(origin))
            return true;
        return Origins().Contains(origin)
            || IsLocalOrigin(origin, "http://127.0.0.1")
            || IsLocalOrigin(origin, "http://localhost");
    }

    public bool Start()
    {
        listener.Prefixes.Add($"http://127.0.0.1:{Port}/");
        try
        {
            listener.Start();
        }
        catch (HttpListenerException e)
        {
            Console.WriteLine($"overlay server: port {Port} unavailable ({e.Message})");
            return false;
        }
        new Thread(AcceptLoop) { IsBackground = true }.Start();
        Console.WriteLine($"overlay server: ws://127.0.0.1:{Port}/ws");
        return true;
    }

    void AcceptLoop()
    {
        while (true)
        {
            HttpListenerContext context;
            try
            {
                context = listener.GetContext();
            }
            catch
            {
                return;
            }
            _ = Task.Run(() => Handle(context));
        }
    }

    async Task Handle(HttpListenerContext context)
    {
        var request = context.Request;
        var origin = request.Headers["Origin"];
        var path = request.Url?.AbsolutePath ?? "/";
        var host = request.Headers["Host"];
        bool localHost = host != null && (host.StartsWith("127.0.0.1:") || host.StartsWith("localhost:"));
        if (!request.IsWebSocketRequest || !OriginAllowed(origin) || !localHost)
        {
            if (request.IsWebSocketRequest && !OriginAllowed(origin))
                Console.WriteLine("overlay server: refused origin " + origin);
            context.Response.StatusCode = 403;
            context.Response.Close();
            return;
        }

        var socket = (await context.AcceptWebSocketAsync(null)).WebSocket;
        var client = new Client { Socket = socket, Legacy = !path.StartsWith("/ws") };
        clients[client] = 0;
        _ = Task.Run(() => SendLoop(client));
        if (client.Legacy)
        {
            foreach (var name in new[] { "CombatData", "LogLine", "ChangeZone", "ChangePrimaryPlayer" })
                Subscribe(client, name);
        }

        try
        {
            await ReceiveLoop(client);
        }
        catch (WebSocketException) { }
        catch (IOException) { }
        finally
        {
            clients.TryRemove(client, out _);
            client.Outbox.CompleteAdding();
            try
            {
                client.Socket.Dispose();
            }
            catch { }
        }
    }

    static async Task SendLoop(Client client)
    {
        try
        {
            foreach (var message in client.Outbox.GetConsumingEnumerable())
                await client.Socket.SendAsync(Encoding.UTF8.GetBytes(message), WebSocketMessageType.Text, true, CancellationToken.None);
        }
        catch { }
    }

    async Task ReceiveLoop(Client client)
    {
        var buffer = new byte[65536];
        while (true)
        {
            var message = new MemoryStream();
            WebSocketReceiveResult result;
            do
            {
                result = await client.Socket.ReceiveAsync(buffer, CancellationToken.None);
                if (result.MessageType == WebSocketMessageType.Close)
                    return;
                message.Write(buffer, 0, result.Count);
                if (message.Length > 16 << 20)
                    return;
            } while (!result.EndOfMessage);
            OnMessage(client, Encoding.UTF8.GetString(message.GetBuffer(), 0, (int)message.Length));
        }
    }

    void Subscribe(Client client, string name)
    {
        if (!KnownEvents.Contains(name))
        {
            if (reportedUnknown.Add(name))
                Console.WriteLine("overlay server: unknown event " + name);
            return;
        }
        lock (client.Subscriptions)
            client.Subscriptions.Add(name);
        JObject? last;
        lock (lastEvents)
            lastEvents.TryGetValue(name, out last);
        if (last != null)
            SendTo(client, last);
    }

    void SendTo(Client client, JObject message)
    {
        if (client.Outbox.IsAddingCompleted)
            return;
        try
        {
            if (!client.Legacy)
            {
                client.Send(message.ToString(Formatting.None));
                return;
            }
            var type = (string)message["type"]!;
            var legacyType = type switch
            {
                "CombatData" => "CombatData",
                "LogLine" => "Chat",
                "ChangeZone" => "ChangeZone",
                "ChangePrimaryPlayer" => "SendCharName",
                _ => null,
            };
            if (legacyType == null)
                return;
            var payload = type == "LogLine"
                ? JsonConvert.SerializeObject((string?)message["rawLine"])
                : message.ToString(Formatting.None);
            client.Send("{\"type\":\"broadcast\",\"msgtype\":\"" + legacyType + "\",\"msg\":" + payload + "}");
        }
        catch (InvalidOperationException) { }
    }

    public bool Has(string name)
    {
        foreach (var client in clients.Keys)
        {
            lock (client.Subscriptions)
            {
                if (client.Subscriptions.Contains(name))
                    return true;
            }
        }
        return false;
    }

    public void Emit(JObject message)
    {
        var type = (string)message["type"]!;
        if (CachedEvents.Contains(type))
        {
            lock (lastEvents)
                lastEvents[type] = message;
        }
        foreach (var client in clients.Keys)
        {
            bool subscribed;
            lock (client.Subscriptions)
                subscribed = client.Subscriptions.Contains(type);
            if (subscribed)
                SendTo(client, message);
        }
    }

    public void Detail(string type, JObject detail)
    {
        Emit(new JObject { ["type"] = type, ["detail"] = detail });
    }

    void OnMessage(Client client, string text)
    {
        if (text == "." || text.Length == 0)
            return;
        JObject message;
        try
        {
            message = JObject.Parse(text);
        }
        catch (JsonException)
        {
            return;
        }
        var call = (string?)message["call"];
        if (call == null)
            return;
        if (LogCalls)
            Console.WriteLine("CALL " + (text.Length > 170 ? text[..170] : text));

        if (call is "subscribe" or "unsubscribe")
        {
            foreach (var name in message["events"] as JArray ?? new JArray())
            {
                if (call == "subscribe")
                {
                    Subscribe(client, (string)name!);
                }
                else
                {
                    lock (client.Subscriptions)
                        client.Subscriptions.Remove((string)name!);
                }
            }
            return;
        }

        JObject? reply;
        try
        {
            reply = HandleCall(call, message);
        }
        catch (Exception e)
        {
            reply = new JObject { ["$error"] = e.Message };
        }
        reply ??= new JObject { ["$isNull"] = true };
        if (message["rseq"] != null)
            reply["rseq"] = message["rseq"];
        if (client.Outbox.IsAddingCompleted)
            return;
        try
        {
            client.Send(reply.ToString(Formatting.None));
        }
        catch (InvalidOperationException) { }
    }

    JObject? HandleCall(string call, JObject m)
    {
        switch (call)
        {
            case "getLanguage":
                return new JObject { ["language"] = "English", ["languageId"] = "1", ["region"] = "Global", ["regionId"] = "1" };
            case "getVersion":
                return new JObject { ["version"] = "0.19.0" };
            case "getCombatants":
                return GetCombatants(m);
            case "saveData":
                Save("op:" + m["key"], m["data"]);
                return null;
            case "loadData":
                lock (data)
                    return new JObject { ["key"] = m["key"], ["data"] = data["op:" + m["key"]]?.DeepClone() };
            case "cactbotSaveData":
                Save("cb:" + m["overlay"], m["data"]);
                return null;
            case "cactbotLoadData":
                lock (data)
                    return data["cb:" + m["overlay"]] is { } saved ? new JObject { ["data"] = saved.DeepClone() } : null;
            case "say":
            case "cactbotSay":
                Say((string?)m["text"]);
                return null;
            case "playSound":
                PlaySound((string?)m["file"]);
                return null;
            case "endEncounter":
                engine.End();
                return null;
            case "broadcast":
                Emit(new JObject { ["type"] = "BroadcastMessage", ["source"] = m["source"], ["msg"] = m["msg"] });
                return null;
            case "cactbotReloadOverlays":
                Detail("onForceReload", new JObject());
                File.WriteAllText(root + "/state/reload-overlays", DateTime.Now.ToString("O"));
                return null;
            case "cactbotRequestState":
            case "cactbotRequestPlayerUpdate":
                ResetState = true;
                return null;
            case "cactbotChooseDirectory":
                return new JObject();
            case "cactbotLoadUser":
                return new JObject { ["detail"] = CactbotUser((string?)m["overlayName"]) };
            default:
                if (reportedUnknown.Add(call))
                    Console.WriteLine("overlay server: unknown call " + call);
                throw new Exception("unknown handler " + call);
        }
    }

    JObject GetCombatants(JObject m)
    {
        var ids = (m["ids"] as JArray)?.Select(x => (uint)x).ToHashSet() ?? new();
        var names = (m["names"] as JArray)?.Select(x => (string)x!).ToHashSet(StringComparer.OrdinalIgnoreCase) ?? new();
        var props = (m["props"] as JArray)?.Select(x => (string)x!).ToHashSet() ?? new();
        var list = Combatants()
            .Where(c => ids.Count == 0 && names.Count == 0 || ids.Contains((uint)c["ID"]!) || names.Contains((string)c["Name"]!))
            .Select(c => props.Count == 0 ? c : new JObject(c.Properties().Where(p => props.Contains(p.Name))));
        return new JObject { ["combatants"] = new JArray(list) };
    }

    JObject CactbotUser(string? overlayName)
    {
        return new JObject
        {
            ["userLocation"] = userDir,
            ["localUserFiles"] = UserFiles(overlayName),
            ["parserLanguage"] = "en",
            ["systemLocale"] = "en-US",
            ["displayLanguage"] = "en",
            ["language"] = "en",
            ["cactbotVersion"] = "0.0.0.0",
            ["overlayPluginVersion"] = "0.19.0.0",
            ["ffxivPluginVersion"] = "3.0.3.5",
            ["actVersion"] = "3.8.5.288",
            ["gameRegion"] = "International",
        };
    }

    void Save(string key, JToken? value)
    {
        lock (data)
        {
            data[key] = value?.DeepClone();
            File.WriteAllText(dataFile + ".tmp", data.ToString());
            File.Move(dataFile + ".tmp", dataFile, true);
        }
    }

    JObject? UserFiles(string? overlayName)
    {
        if (!Directory.Exists(userDir))
            return null;
        var files = new JObject();
        foreach (var path in Directory.EnumerateFiles(userDir, "*", SearchOption.AllDirectories))
        {
            var relative = Path.GetRelativePath(userDir, path);
            var extension = Path.GetExtension(path);
            if (extension is not (".js" or ".css" or ".txt"))
                continue;
            var top = relative.Contains('/') ? relative[..relative.IndexOf('/')] : Path.GetFileNameWithoutExtension(relative);
            if (overlayName != null && extension != ".txt" && top != overlayName)
                continue;
            if (new FileInfo(path).LinkTarget != null)
                continue;
            var source = File.ReadAllText(path);
            files[relative] = extension == ".txt" ? source : source + "\n//# sourceURL=" + path;
        }
        return files;
    }

    void Say(string? text)
    {
        if (string.IsNullOrWhiteSpace(text))
            return;
        lock (sayLock)
        {
            if ((DateTime.Now - lastSay).TotalMilliseconds < 50)
                return;
            lastSay = DateTime.Now;
        }
        Speak("--", text.Length > 300 ? text[..300] : text);
    }

    void PlaySound(string? file)
    {
        if (!string.IsNullOrWhiteSpace(file))
            Speak("--file", file);
    }

    void Speak(params string[] args)
    {
        if (Interlocked.Exchange(ref speechThreadStarted, 1) == 0)
            new Thread(SpeechLoop) { IsBackground = true, Name = "tts" }.Start();
        speech.TryAdd((DateTime.Now, args));
    }

    void SpeechLoop()
    {
        foreach (var (queued, args) in speech.GetConsumingEnumerable())
        {
            if ((DateTime.Now - queued).TotalSeconds > 5)
                continue;
            try
            {
                var start = new ProcessStartInfo("python3") { UseShellExecute = false };
                start.ArgumentList.Add("-I");
                start.ArgumentList.Add(root + "/actux/tts.py");
                foreach (var arg in args)
                    start.ArgumentList.Add(arg);
                using var process = Process.Start(start);
                process?.WaitForExit(20000);
            }
            catch (Exception e)
            {
                Console.WriteLine("tts: " + e.Message);
            }
        }
    }
}
