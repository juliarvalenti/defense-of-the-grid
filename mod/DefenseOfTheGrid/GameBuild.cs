using System.Security.Cryptography;

namespace DefenseOfTheGrid;

/// <summary>
/// Identifies the game build by hashing its compiled code: GameAssembly.dll (the IL2CPP
/// native code) followed by global-metadata.dat (type info and string literals).
/// Two clients with the same hash run the same game logic, which rollback requires.
/// </summary>
public static class GameBuild
{
    private static readonly string[] Files =
    {
        "GameAssembly.dll",
        Path.Combine("BattleForTheGrid_Data", "il2cpp_data", "Metadata", "global-metadata.dat"),
    };

    public static string Hash(string gameRoot)
    {
        using var sha = SHA256.Create();
        foreach (var relative in Files)
        {
            var bytes = File.ReadAllBytes(Path.Combine(gameRoot, relative));
            sha.TransformBlock(bytes, 0, bytes.Length, null, 0);
        }
        sha.TransformFinalBlock(Array.Empty<byte>(), 0, 0);
        return Convert.ToHexString(sha.Hash!).ToLowerInvariant();
    }
}
