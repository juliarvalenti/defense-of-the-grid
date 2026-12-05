using HarmonyLib;
using MelonLoader;
using MelonLoader.Utils;

[assembly: MelonInfo(typeof(DefenseOfTheGrid.Mod), "Defense of the Grid", "0.1.0", "Defense of the Grid contributors")]
[assembly: MelonGame("nWay Inc", "Power Rangers - Battle for The Grid")] // from BattleForTheGrid_Data/app.info

namespace DefenseOfTheGrid;

public class Mod : MelonMod
{
    // Bump with server/dotg/__init__.py PROTOCOL_VERSION.
    public const int ProtocolVersion = 1;

    internal static ServerList Servers = null!;
    internal static string BuildHash = "";

    public override void OnInitializeMelon()
    {
        Servers = ServerList.Load(Path.Combine(MelonEnvironment.UserDataDirectory, "DefenseOfTheGrid", "servers.json"));
        BuildHash = GameBuild.Hash(MelonEnvironment.GameRootDirectory);
        LoggerInstance.Msg($"Build {BuildHash[..12]}, server {Servers.Selected.Name} ({Servers.Selected.Host}:{Servers.Selected.Port})");
        LoggerInstance.Msg($"Edit {Servers.Path} to add or pick servers.");
    }

    internal static string VersionUrl()
    {
        var s = Servers.Selected;
        // {market} and {version} are filled in by the game itself.
        return $"http://{s.Host}:{s.Port}/auth/version?market={{market}}&version={{version}}"
             + $"&dotg_build={BuildHash}&dotg_mod={Info.Version}&dotg_proto={ProtocolVersion}";
    }

    private static MelonInfoAttribute Info => Melon<Mod>.Instance.Info;
}

/// <summary>
/// The game's only hardcoded server address: LaunchContext.LoadPlayerLaunchContext() returns
/// { "VersionUrl": "https://prod.prcon.nwaygames.com:25000/auth/version?..." }.
/// Everything else (frontend, nWayPlay, arena, STUN) comes from the server's replies.
/// </summary>
[HarmonyPatch(typeof(Il2Cpp.LaunchContext), nameof(Il2Cpp.LaunchContext.LoadPlayerLaunchContext))]
internal static class LaunchContextPatch
{
    private static void Postfix(ref string __result)
    {
        var url = Mod.VersionUrl();
        __result = "{ \"VersionUrl\": \"" + url + "\" }";
        Melon<Mod>.Logger.Msg($"VersionUrl -> {url}");
    }
}
