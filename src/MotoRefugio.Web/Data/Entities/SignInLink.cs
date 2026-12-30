namespace MotoRefugio.Web.Data.Entities;

public class SignInLink
{
    public long Id { get; set; }

    public string Kind { get; set; } = string.Empty;

    public byte[] TokenHash { get; set; } = [];

    public long? AccountId { get; set; }

    public string? PendingEmail { get; set; }

    public string TargetPath { get; set; } = string.Empty;

    public DateTimeOffset ExpiresAt { get; set; }

    public DateTimeOffset? UsedAt { get; set; }
}
