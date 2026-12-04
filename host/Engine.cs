using System.Globalization;
using FFXIV_ACT_Plugin.Common;
using Newtonsoft.Json.Linq;

class Actor
{
    public string Name = "";
    public string Job = "";
    public long Damage, Healed, OverHeal, Shield, DamageTaken, HealsTaken, MaxHit, MaxHeal;
    public int Hits, Crits, DirectHits, CritDirectHits, Swings, Misses, Heals, CritHeals, Deaths, Kills, Blocked, Parried;
    public string MaxHitName = "";
    public string MaxHealName = "";
    public DateTime First, Last;
    public readonly Queue<(DateTime Time, long Damage)> Recent = new();
}

class Encounter
{
    public string Zone = "";
    public DateTime Start, Last;
    public bool Active = true;
    public readonly Dictionary<string, Actor> Actors = new();
    public readonly Dictionary<string, long> EnemyDamageTaken = new();
    public readonly HashSet<string> Party = new();
    public readonly HashSet<string> Alliance = new();

    public Actor Get(string name)
    {
        if (!Actors.TryGetValue(name, out var actor))
        {
            actor = new Actor { Name = name };
            Actors[name] = actor;
        }
        return actor;
    }

    public double Seconds => Math.Max(1, (Last - Start).TotalSeconds);
}

class Engine
{
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    static readonly string[] JobAbbreviations =
        "Adv,Gla,Pgl,Mrd,Lnc,Arc,Cnj,Thm,Crp,Bsm,Arm,Gsm,Ltw,Wvr,Alc,Cul,Min,Btn,Fsh,Pld,Mnk,War,Drg,Brd,Whm,Blm,Acn,Smn,Sch,Rog,Nin,Mch,Drk,Ast,Sam,Rdm,Blu,Gnb,Dnc,Rpr,Sge,Vpr,Pct,Bst"
            .Split(',');

    readonly object sync = new();
    readonly HashSet<string> players = new();
    readonly Dictionary<string, string> jobs = new();
    readonly Dictionary<string, string> namesById = new();
    readonly HashSet<string> partyIds = new();
    readonly HashSet<string> allianceIds = new();
    readonly Dictionary<string, Enemy> enemies = new();
    HashSet<string> memoryParty = new();
    HashSet<string> memoryAlliance = new();
    string myName = "";
    DateTime clock;

    public Encounter? Cur;
    public readonly List<Encounter> History = new();
    public string Zone = "";
    public double IdleSec = 6;
    public string MyId = "";
    public Action? OnState;
    public Action<JObject>? OnEnded;

    public static string[] JobNames => JobAbbreviations;

    static string Filter => Settings.Val("parseFilter", "party");

    public bool InCombat
    {
        get
        {
            lock (sync)
                return Cur is { Active: true };
        }
    }

    public void Tick(DateTime now)
    {
        lock (sync)
        {
            if (now > clock)
                clock = now;
            if (Cur is { Active: true } && (clock - Cur.Last).TotalSeconds > IdleSec)
                End();
        }
    }

    public void End()
    {
        lock (sync)
        {
            if (Cur is not { Active: true })
                return;
            Cur.Party.UnionWith(Members(false));
            Cur.Alliance.UnionWith(Members(true));
            Cur.Active = false;
            if (Cur.Actors.Values.Any(a => a.Damage > 0))
            {
                History.Add(Cur);
                if (History.Count > 100)
                    History.RemoveAt(0);
                if (OnEnded != null)
                    ReportEnded(Cur);
            }
            OnState?.Invoke();
        }
    }

    void ReportEnded(Encounter encounter)
    {
        try
        {
            var data = CombatData();
            if (data["Combatant"] is not JObject combatants || combatants.Count == 0)
                return;
            data["start"] = encounter.Start.ToString("O");
            data["end"] = encounter.Last.ToString("O");
            if (Boss(encounter) is { } boss)
                data["boss"] = boss;
            OnEnded!(data);
        }
        catch { }
    }

    public bool SetEncounter(DateTime time, string attacker, string victim)
    {
        lock (sync)
        {
            Tick(time);
            if (!Counted(attacker) && !Counted(victim))
                return Cur is { Active: true };
            if (Cur is not { Active: true })
            {
                Cur = new Encounter { Start = time, Last = time, Zone = Zone };
                OnState?.Invoke();
            }
            if (time > Cur.Last)
                Cur.Last = time;
            return true;
        }
    }

    bool Counted(string name)
    {
        if (name == "YOU" || name == "Limit Break")
            return true;
        return Filter switch
        {
            "self" => false,
            "party" => Members(false).Contains(name),
            "alliance" => Members(true).Contains(name),
            _ => true,
        };
    }

    public void Line(string[] f)
    {
        if (f.Length < 3)
            return;
        lock (sync)
        {
            switch (f[0])
            {
                case "01":
                    enemies.Clear();
                    break;
                case "02":
                    if (f.Length < 4)
                        break;
                    MyId = f[2];
                    myName = f[3];
                    AddPlayer(f[2], f[3], -1);
                    break;
                case "03":
                    if (f.Length > 5)
                        AddPlayer(f[2], f[3], int.TryParse(f[4], NumberStyles.HexNumber, Inv, out var job) ? job : -1);
                    break;
                case "11":
                    ReadPartyList(f);
                    break;
                case "21":
                case "22":
                    ReadAbility(f);
                    break;
                case "25":
                    if (f[2].StartsWith("40") && enemies.TryGetValue(f[2], out var dead))
                        dead.Hp = 0;
                    break;
                case "37":
                    if (f.Length > 6 && f[2].StartsWith("40"))
                        UpdateEnemy(f[1], f[2], f[3], f[5], f[6], false, false);
                    break;
                case "39":
                    if (f.Length > 5 && f[2].StartsWith("40"))
                        UpdateEnemy(f[1], f[2], f[3], f[4], f[5], false, false);
                    break;
            }
        }
    }

    void ReadAbility(string[] f)
    {
        if (f.Length < 4)
            return;
        AddPlayer(f[2], f[3], -1);
        if (f.Length > 7)
            AddPlayer(f[6], f[7], -1);
        if (f.Length > 25 && f[6].StartsWith("40"))
            UpdateEnemy(f[1], f[6], f[7], f[24], f[25], f[2].StartsWith("10"), true);
        if (f.Length > 35 && f[2].StartsWith("40"))
            UpdateEnemy(f[1], f[2], f[3], f[34], f[35], false, true);
    }

    void ReadPartyList(string[] f)
    {
        if (!int.TryParse(f[2], out var partySize))
            return;
        partyIds.Clear();
        allianceIds.Clear();
        for (int i = 3; i < f.Length; i++)
        {
            if (f[i].Length != 8)
                continue;
            (i - 3 < partySize ? partyIds : allianceIds).Add(f[i]);
        }
    }

    void AddPlayer(string id, string name, int job)
    {
        if (id.Length != 8 || !id.StartsWith("10") || name.Length == 0)
            return;
        if (id == MyId)
            name = "YOU";
        players.Add(name);
        namesById[id] = name;
        if (job > 0 && job < JobAbbreviations.Length)
            jobs[name] = JobAbbreviations[job];
    }

    class Enemy
    {
        public string Name = "";
        public long Hp = -1;
        public long MaxHp;
        public DateTime LastHit;
    }

    void UpdateEnemy(string time, string id, string name, string hp, string maxHp, bool hitByPlayer, bool beforeHit)
    {
        if (!enemies.TryGetValue(id, out var enemy))
        {
            enemy = new Enemy();
            enemies[id] = enemy;
        }
        if (name.Length > 0)
            enemy.Name = name;
        if (long.TryParse(maxHp, out var max) && max > 0)
            enemy.MaxHp = max;
        if (long.TryParse(hp, out var current) && current >= 0)
            enemy.Hp = beforeHit && enemy.Hp >= 0 ? Math.Min(enemy.Hp, current) : current;
        if (hitByPlayer)
            enemy.LastHit = DateTime.TryParse(time, Inv, DateTimeStyles.None, out var t) ? t : clock;
    }

    JObject? Boss(Encounter encounter)
    {
        var fought = enemies.Values
            .Where(e => e.LastHit >= encounter.Start && e.MaxHp > 0 && e.Hp >= 0 && e.Name.Length > 0)
            .ToList();
        if (fought.Count == 0)
            return null;
        var nearEnd = fought.Where(e => (encounter.Last - e.LastHit).TotalSeconds <= 30).ToList();
        var boss = (nearEnd.Count > 0 ? nearEnd : fought)
            .OrderByDescending(e => e.MaxHp)
            .ThenByDescending(e => e.LastHit)
            .First();
        return new JObject
        {
            ["name"] = boss.Name,
            ["hp"] = boss.Hp,
            ["maxHp"] = boss.MaxHp,
            ["pct"] = Math.Round(100.0 * boss.Hp / boss.MaxHp, 1),
        };
    }

    public void SetMemParty(IEnumerable<string> party, IEnumerable<string> alliance)
    {
        lock (sync)
        {
            memoryParty = party.Select(n => n == myName ? "YOU" : n).ToHashSet();
            memoryAlliance = alliance.Select(n => n == myName ? "YOU" : n).ToHashSet();
        }
    }

    HashSet<string> Members(bool alliance)
    {
        var members = new HashSet<string>(memoryParty);
        foreach (var id in partyIds)
        {
            if (namesById.TryGetValue(id, out var name))
                members.Add(name);
        }
        if (alliance)
        {
            members.UnionWith(memoryAlliance);
            foreach (var id in allianceIds)
            {
                if (namesById.TryGetValue(id, out var name))
                    members.Add(name);
            }
        }
        return members;
    }

    static string Tag(Dictionary<string, object>? tags, string key)
    {
        if (tags != null && tags.TryGetValue(key, out var value))
            return value?.ToString() ?? "";
        return "";
    }

    public void Add(int swingType, bool critical, string special, long amount, DateTime time, string ability,
        string attacker, string damageType, string victim, Dictionary<string, object>? tags)
    {
        lock (sync)
        {
            if (time > clock)
                clock = time;
            if (Cur is not { Active: true })
                return;

            if (swingType == 1)
            {
                if (amount == -3)
                {
                    Cur.Get(victim).Deaths++;
                    Cur.Get(attacker).Kills++;
                }
                return;
            }
            if (swingType is 6 or 7 or 8 or 9 or 10)
                return;

            var source = Cur.Get(attacker);
            var target = Cur.Get(victim);
            var job = Tag(tags, "Job");
            if (job.Length > 0)
                source.Job = job;
            else if (jobs.TryGetValue(attacker, out var knownJob))
                source.Job = knownJob;

            if (swingType is 0 or 2 or 3)
                AddDamage(source, target, special, amount, time, ability, victim, critical, tags);
            else if (swingType is 4 or 5 or 11 && amount >= 0)
                AddHeal(source, target, swingType, amount, ability, critical, tags);
        }
    }

    void AddDamage(Actor source, Actor target, string special, long amount, DateTime time, string ability, string victim,
        bool critical, Dictionary<string, object>? tags)
    {
        if (special == "Cancelled")
            return;
        source.Swings++;
        if (amount < 0)
        {
            source.Misses++;
            return;
        }
        source.Hits++;
        source.Damage += amount;
        target.DamageTaken += amount;
        if (source.First == default)
            source.First = time;
        source.Last = time;

        bool directHit = Tag(tags, "DirectHit") == "True";
        if (critical)
            source.Crits++;
        if (directHit)
            source.DirectHits++;
        if (critical && directHit)
            source.CritDirectHits++;
        if (special.Contains("Block"))
            target.Blocked++;
        if (special.Contains("Parr"))
            target.Parried++;
        if (amount > source.MaxHit)
        {
            source.MaxHit = amount;
            source.MaxHitName = ability;
        }

        source.Recent.Enqueue((time, amount));
        while (source.Recent.Count > 0 && (time - source.Recent.Peek().Time).TotalSeconds > 60)
            source.Recent.Dequeue();

        if (!players.Contains(victim))
            Cur!.EnemyDamageTaken[victim] = Cur.EnemyDamageTaken.GetValueOrDefault(victim) + amount;
    }

    static void AddHeal(Actor source, Actor target, int swingType, long amount, string ability, bool critical,
        Dictionary<string, object>? tags)
    {
        source.Heals++;
        source.Healed += amount;
        target.HealsTaken += amount;
        if (critical)
            source.CritHeals++;
        if (swingType == 11)
            source.Shield += amount;
        if (long.TryParse(Tag(tags, "overheal"), out var overheal))
            source.OverHeal += overheal;
        if (amount > source.MaxHeal)
        {
            source.MaxHeal = amount;
            source.MaxHealName = ability;
        }
    }

    public static string Short(double value, bool round = false)
    {
        if (value >= 1e6)
            return (value / 1e6).ToString("0.00", Inv) + "M";
        if (value >= 1e3)
            return (value / 1e3).ToString(round ? "0" : "0.00", Inv) + "K";
        return value.ToString("0", Inv);
    }

    static string Percent(double part, double total)
    {
        if (total <= 0)
            return "0%";
        return Math.Round(100 * part / total).ToString(Inv) + "%";
    }

    static string Fixed2(double value) => value.ToString("0.00", Inv);

    static string Whole(double value) => value.ToString("0", Inv);

    IEnumerable<Actor> Allies(Encounter encounter)
    {
        var filter = Filter;
        if (encounter.Active && filter is "party" or "alliance")
        {
            encounter.Party.UnionWith(Members(false));
            encounter.Alliance.UnionWith(Members(true));
        }
        return encounter.Actors.Values.Where(a =>
            (players.Contains(a.Name) || a.Name == "YOU" || a.Name == "Limit Break")
            && (a.Damage > 0 || a.Healed > 0 || a.DamageTaken > 0 || a.Deaths > 0)
            && filter switch
            {
                "self" => a.Name == "YOU",
                "party" => a.Name == "YOU" || a.Name == "Limit Break" || encounter.Party.Contains(a.Name),
                "alliance" => a.Name == "YOU" || a.Name == "Limit Break" || encounter.Alliance.Contains(a.Name),
                _ => true,
            });
    }

    public JObject CombatData()
    {
        lock (sync)
        {
            var encounter = Cur;
            if (encounter == null)
            {
                return new JObject
                {
                    ["type"] = "CombatData",
                    ["Encounter"] = new JObject(),
                    ["Combatant"] = new JObject(),
                    ["isActive"] = "false",
                };
            }

            var allies = Allies(encounter).OrderByDescending(a => a.Damage).ToList();
            var view = new CombatView(encounter, allies, clock);
            var title = encounter.EnemyDamageTaken.OrderByDescending(x => x.Value).Select(x => x.Key).FirstOrDefault() ?? "Encounter";

            var total = new Actor
            {
                First = encounter.Start,
                Last = encounter.Last,
                Damage = view.TotalDamage,
                Healed = view.TotalHealed,
                OverHeal = allies.Sum(a => a.OverHeal),
                Shield = allies.Sum(a => a.Shield),
                DamageTaken = allies.Sum(a => a.DamageTaken),
                HealsTaken = allies.Sum(a => a.HealsTaken),
                Hits = allies.Sum(a => a.Hits),
                Crits = allies.Sum(a => a.Crits),
                DirectHits = allies.Sum(a => a.DirectHits),
                CritDirectHits = allies.Sum(a => a.CritDirectHits),
                Swings = allies.Sum(a => a.Swings),
                Misses = allies.Sum(a => a.Misses),
                Heals = allies.Sum(a => a.Heals),
                CritHeals = allies.Sum(a => a.CritHeals),
                Deaths = allies.Sum(a => a.Deaths),
                Kills = allies.Sum(a => a.Kills),
            };
            var topHit = allies.MaxBy(a => a.MaxHit);
            if (topHit != null)
            {
                total.MaxHit = topHit.MaxHit;
                total.MaxHitName = topHit.Name + "-" + topHit.MaxHitName;
            }
            var topHeal = allies.MaxBy(a => a.MaxHeal);
            if (topHeal != null)
            {
                total.MaxHeal = topHeal.MaxHeal;
                total.MaxHealName = topHeal.Name + "-" + topHeal.MaxHealName;
            }

            var summary = view.Describe(total);
            summary.Remove("name");
            summary.Remove("Job");
            summary["title"] = title;
            summary["CurrentZoneName"] = encounter.Zone;
            foreach (var seconds in new[] { 10, 30, 60 })
                summary[$"Last{seconds}DPS"] = Whole(allies.Sum(a => view.RecentDps(a, seconds)));

            var combatants = new JObject();
            foreach (var actor in allies)
                combatants[actor.Name] = view.Describe(actor);

            return new JObject
            {
                ["type"] = "CombatData",
                ["Encounter"] = summary,
                ["Combatant"] = combatants,
                ["isActive"] = encounter.Active ? "true" : "false",
            };
        }
    }

    class CombatView
    {
        readonly double seconds;
        readonly string duration;
        readonly DateTime clock;
        public readonly long TotalDamage;
        public readonly long TotalHealed;

        public CombatView(Encounter encounter, List<Actor> allies, DateTime clock)
        {
            this.clock = clock;
            seconds = encounter.Seconds;
            var length = TimeSpan.FromSeconds(Math.Floor((encounter.Last - encounter.Start).TotalSeconds));
            duration = length.TotalHours >= 1 ? length.ToString(@"h\:mm\:ss") : length.ToString(@"mm\:ss");
            TotalDamage = allies.Sum(a => a.Damage);
            TotalHealed = allies.Sum(a => a.Healed);
        }

        public double RecentDps(Actor actor, int window)
        {
            var damage = actor.Recent.Where(x => (clock - x.Time).TotalSeconds <= window).Sum(x => x.Damage);
            return damage / Math.Max(1, Math.Min(window, seconds));
        }

        public JObject Describe(Actor a)
        {
            double active = Math.Max(1, (a.Last - a.First).TotalSeconds);
            double dps = a.Damage / active;
            double encDps = a.Damage / seconds;
            double encHps = a.Healed / seconds;
            double toHit = a.Swings == 0 ? 100 : 100.0 * a.Hits / a.Swings;
            return new JObject
            {
                ["n"] = "\n",
                ["t"] = "\t",
                ["name"] = a.Name,
                ["duration"] = duration,
                ["DURATION"] = Whole(seconds),
                ["damage"] = Whole(a.Damage),
                ["damage-m"] = Fixed2(a.Damage / 1e6),
                ["damage-b"] = Fixed2(a.Damage / 1e9),
                ["damage-*"] = Short(a.Damage),
                ["DAMAGE-k"] = Whole(a.Damage / 1e3),
                ["DAMAGE-m"] = Whole(a.Damage / 1e6),
                ["DAMAGE-b"] = Whole(a.Damage / 1e9),
                ["DAMAGE-*"] = Short(a.Damage, true),
                ["damage%"] = Percent(a.Damage, TotalDamage),
                ["dps"] = Fixed2(dps),
                ["dps-*"] = Short(dps),
                ["DPS"] = Whole(dps),
                ["DPS-k"] = Whole(dps / 1e3),
                ["DPS-m"] = Whole(dps / 1e6),
                ["DPS-*"] = Short(dps, true),
                ["encdps"] = Fixed2(encDps),
                ["encdps-*"] = Short(encDps),
                ["ENCDPS"] = Whole(encDps),
                ["ENCDPS-k"] = Whole(encDps / 1e3),
                ["ENCDPS-m"] = Whole(encDps / 1e6),
                ["ENCDPS-*"] = Short(encDps, true),
                ["hits"] = Whole(a.Hits),
                ["crithits"] = Whole(a.Crits),
                ["crithit%"] = Percent(a.Crits, a.Hits),
                ["crittypes"] = "0.0%L - 0.0%F - 0.0%M",
                ["misses"] = Whole(a.Misses),
                ["hitfailed"] = Whole(a.Misses),
                ["swings"] = Whole(a.Swings),
                ["tohit"] = Fixed2(toHit),
                ["TOHIT"] = Whole(toHit),
                ["maxhit"] = $"{a.MaxHitName}-{a.MaxHit}",
                ["MAXHIT"] = Whole(a.MaxHit),
                ["maxhit-*"] = $"{a.MaxHitName}-{Short(a.MaxHit)}",
                ["MAXHIT-*"] = Short(a.MaxHit),
                ["healed"] = Whole(a.Healed),
                ["healed%"] = Percent(a.Healed, TotalHealed),
                ["enchps"] = Fixed2(encHps),
                ["enchps-*"] = Short(encHps),
                ["ENCHPS"] = Whole(encHps),
                ["ENCHPS-k"] = Whole(encHps / 1e3),
                ["ENCHPS-m"] = Whole(encHps / 1e6),
                ["ENCHPS-*"] = Short(encHps, true),
                ["critheals"] = Whole(a.CritHeals),
                ["critheal%"] = Percent(a.CritHeals, a.Heals),
                ["heals"] = Whole(a.Heals),
                ["cures"] = "0",
                ["maxheal"] = $"{a.MaxHealName}-{a.MaxHeal}",
                ["MAXHEAL"] = Whole(a.MaxHeal),
                ["maxhealward"] = $"{a.MaxHealName}-{a.MaxHeal}",
                ["MAXHEALWARD"] = Whole(a.MaxHeal),
                ["maxheal-*"] = $"{a.MaxHealName}-{Short(a.MaxHeal)}",
                ["MAXHEAL-*"] = Short(a.MaxHeal),
                ["maxhealward-*"] = $"{a.MaxHealName}-{Short(a.MaxHeal)}",
                ["MAXHEALWARD-*"] = Short(a.MaxHeal),
                ["damagetaken"] = Whole(a.DamageTaken),
                ["damagetaken-*"] = Short(a.DamageTaken),
                ["healstaken"] = Whole(a.HealsTaken),
                ["healstaken-*"] = Short(a.HealsTaken),
                ["powerdrain"] = "0",
                ["powerheal"] = "0",
                ["kills"] = Whole(a.Kills),
                ["deaths"] = Whole(a.Deaths),
                ["threatstr"] = "+(0)0/-(0)0",
                ["threatdelta"] = "0",
                ["Last10DPS"] = Whole(RecentDps(a, 10)),
                ["Last30DPS"] = Whole(RecentDps(a, 30)),
                ["Last60DPS"] = Whole(RecentDps(a, 60)),
                ["Last180DPS"] = Whole(encDps),
                ["Job"] = a.Job,
                ["ParryPct"] = Percent(a.Parried, Math.Max(1, a.Swings)),
                ["BlockPct"] = Percent(a.Blocked, Math.Max(1, a.Swings)),
                ["IncToHit"] = "100.00",
                ["OverHealPct"] = Percent(a.OverHeal, a.Healed),
                ["DirectHitPct"] = Percent(a.DirectHits, a.Hits),
                ["DirectHitCount"] = Whole(a.DirectHits),
                ["CritDirectHitCount"] = Whole(a.CritDirectHits),
                ["CritDirectHitPct"] = Percent(a.CritDirectHits, a.Hits),
                ["overHeal"] = Whole(a.OverHeal),
                ["damageShield"] = Whole(a.Shield),
                ["absorbHeal"] = "0",
            };
        }
    }
}

class EngineWrap : Wrap, IActWrapper
{
    public readonly Engine E;

    public EngineWrap(Engine engine)
    {
        E = engine;
        CharName = "YOU";
    }

    bool IActWrapper.InCombat => E.InCombat;

    bool IActWrapper.SetEncounter(DateTime time, string attacker, string victim) => E.SetEncounter(time, attacker, victim);

    void IActWrapper.AddCombatAction(int swingType, bool critical, string special, long damage, DateTime time, int sort,
        string ability, string attacker, string damageType, string victim, Dictionary<string, object> tags)
    {
        E.Add(swingType, critical, special, damage, time, ability, attacker, damageType, victim, tags);
    }

    void IActWrapper.ChangeZone(string zone)
    {
        E.End();
        E.Zone = zone.Trim();
    }

    void IActWrapper.EndCombat(bool export) => E.End();

    void IActWrapper.ActCommands(string command)
    {
        if (command == "end")
            E.End();
    }
}
