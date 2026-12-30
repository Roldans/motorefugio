namespace MotoRefugio.Web.Data.Entities;

public static class SignInKinds
{
    public const string Magic = "magic";

    public const string EmailLink = "email_link";
}

public class Session
{
    public string Key { get; set; } = string.Empty;

    public long AccountId { get; set; }

    public string SignInKind { get; set; } = string.Empty;

    public byte[] Ticket { get; set; } = [];

    public DateTimeOffset ExpiresAt { get; set; }
}
