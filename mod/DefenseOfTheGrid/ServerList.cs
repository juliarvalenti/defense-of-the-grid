using System.Text.Json;
using System.Text.Json.Serialization;

namespace DefenseOfTheGrid;

/// <summary>
/// Saved servers, in UserData/DefenseOfTheGrid/servers.json:
/// { "selected": 0, "servers": [ { "name": "Local", "host": "127.0.0.1", "port": 25000 } ] }
/// TODO: a picker screen (launcher first, in-game later) that edits this file.
/// </summary>
public class ServerList
{
    public record Server(string Name, string Host, int Port);

    [JsonPropertyName("selected")] public int SelectedIndex { get; set; }
    [JsonPropertyName("servers")] public List<Server> Entries { get; set; } = new();
    [JsonIgnore] public string Path { get; private set; } = "";

    [JsonIgnore]
    public Server Selected => Entries[Math.Clamp(SelectedIndex, 0, Entries.Count - 1)];

    private static readonly JsonSerializerOptions Json = new()
    {
        WriteIndented = true,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    };

    public static ServerList Load(string path)
    {
        ServerList list;
        try
        {
            list = File.Exists(path)
                ? JsonSerializer.Deserialize<ServerList>(File.ReadAllText(path), Json) ?? new ServerList()
                : new ServerList();
        }
        catch (JsonException)
        {
            list = new ServerList();
        }
        if (list.Entries.Count == 0)
            list.Entries.Add(new Server("Local", "127.0.0.1", 25000));
        list.Path = path;
        list.Save();
        return list;
    }

    public void Save()
    {
        Directory.CreateDirectory(System.IO.Path.GetDirectoryName(Path)!);
        File.WriteAllText(Path, JsonSerializer.Serialize(this, Json));
    }
}
