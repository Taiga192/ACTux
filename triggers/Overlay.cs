using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Net.WebSockets;
using System.Text;
using System.Threading;

namespace Triggers
{
    public class Overlay
    {
        static readonly string[] Events = { "LogLine", "ChangeZone", "ChangePrimaryPlayer", "InCombat", "CombatData" };

        readonly Uri address;
        readonly object sendLock = new object();
        readonly ConcurrentDictionary<int, BlockingCollection<Dictionary<string, object>>> waiting = new ConcurrentDictionary<int, BlockingCollection<Dictionary<string, object>>>();
        ClientWebSocket socket;
        int sequence;

        public event Action<Dictionary<string, object>> Received;
        public event Action Connected;

        public bool IsConnected { get; private set; }
        public DateTime LastConnected { get; private set; } = DateTime.Now;

        public Overlay(Uri address)
        {
            this.address = address;
        }

        public void Start()
        {
            new Thread(Run) { IsBackground = true, Name = "overlay" }.Start();
        }

        public void Send(Dictionary<string, object> message)
        {
            var current = socket;
            if (current == null || !IsConnected)
                return;
            var bytes = Encoding.UTF8.GetBytes(Json.Write(message));
            lock (sendLock)
            {
                try
                {
                    current.SendAsync(new ArraySegment<byte>(bytes), WebSocketMessageType.Text, true, CancellationToken.None).GetAwaiter().GetResult();
                }
                catch (Exception e)
                {
                    Log.Write("overlay send failed: " + e.Message);
                }
            }
        }

        public Dictionary<string, object> Call(Dictionary<string, object> message, int timeout)
        {
            var id = Interlocked.Increment(ref sequence);
            var reply = new BlockingCollection<Dictionary<string, object>>(1);
            waiting[id] = reply;
            try
            {
                message["rseq"] = id;
                Send(message);
                return reply.TryTake(out var answer, timeout) ? answer : null;
            }
            finally
            {
                waiting.TryRemove(id, out _);
            }
        }

        void Run()
        {
            while (true)
            {
                try
                {
                    using (var connection = new ClientWebSocket())
                    {
                        connection.ConnectAsync(address, CancellationToken.None).GetAwaiter().GetResult();
                        socket = connection;
                        IsConnected = true;
                        LastConnected = DateTime.Now;
                        Log.Write("connected to " + address);
                        Send(new Dictionary<string, object> { ["call"] = "subscribe", ["events"] = Events });
                        Connected?.Invoke();
                        Receive(connection);
                    }
                }
                catch (Exception e)
                {
                    if (IsConnected)
                        Log.Write("overlay connection lost: " + e.Message);
                }
                if (IsConnected)
                    LastConnected = DateTime.Now;
                IsConnected = false;
                socket = null;
                Thread.Sleep(2000);
            }
        }

        void Receive(ClientWebSocket connection)
        {
            var buffer = new byte[65536];
            var message = new MemoryStream();
            while (connection.State == WebSocketState.Open)
            {
                var result = connection.ReceiveAsync(new ArraySegment<byte>(buffer), CancellationToken.None).GetAwaiter().GetResult();
                if (result.MessageType == WebSocketMessageType.Close)
                    return;
                message.Write(buffer, 0, result.Count);
                if (!result.EndOfMessage)
                    continue;
                var text = Encoding.UTF8.GetString(message.GetBuffer(), 0, (int)message.Length);
                message.SetLength(0);
                Dispatch(text);
            }
        }

        void Dispatch(string text)
        {
            Dictionary<string, object> parsed;
            try
            {
                parsed = Json.Read(text);
            }
            catch (Exception e)
            {
                Log.Write("overlay message not readable: " + e.Message);
                return;
            }
            if (parsed == null)
                return;
            if (parsed.TryGetValue("rseq", out var rseq) && rseq is int id && waiting.TryGetValue(id, out var reply))
            {
                reply.TryAdd(parsed);
                return;
            }
            try
            {
                Received?.Invoke(parsed);
            }
            catch (Exception e)
            {
                Log.Write("event handling failed: " + e);
            }
        }
    }
}
