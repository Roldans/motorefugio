namespace MotoRefugio.Web.Data.Entities;

public class Account
{
    public long Id { get; set; }

    public Guid PublicId { get; set; } = Guid.NewGuid();

    public string Email { get; set; } = string.Empty;

    public string Pseudonym { get; set; } = string.Empty;

    public string[] Languages { get; set; } = [];

    public string InterfaceLanguage { get; set; } = string.Empty;

    public string? Bike { get; set; }

    public bool IsTraveller { get; set; }

    public bool IsModerator { get; set; }

    public DateOnly LastActivityOn { get; set; }

    public DateOnly? InactivityWarnedOn { get; set; }

    public bool NotificationsOptOut { get; set; }
}
