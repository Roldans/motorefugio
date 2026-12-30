namespace MotoRefugio.Web.Data.Entities;

public class AbuseLogEntry
{
    public long Id { get; set; }

    public string Kind { get; set; } = string.Empty;

    public byte[] KeyHash { get; set; } = [];

    public DateTimeOffset CreatedAt { get; set; }
}
