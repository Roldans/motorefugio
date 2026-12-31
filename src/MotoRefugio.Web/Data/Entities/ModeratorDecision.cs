namespace MotoRefugio.Web.Data.Entities;

public class ModeratorDecision
{
    public long Id { get; set; }

    public string Action { get; set; } = string.Empty;

    public Guid? SubjectPublicId { get; set; }

    public string TargetLabel { get; set; } = string.Empty;

    public string? Reason { get; set; }

    public DateTimeOffset DecidedAt { get; set; }
}
