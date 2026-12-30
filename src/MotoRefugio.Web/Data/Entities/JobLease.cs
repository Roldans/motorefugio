namespace MotoRefugio.Web.Data.Entities;

public class JobLease
{
    public string JobName { get; set; } = string.Empty;

    public DateTimeOffset LeasedUntil { get; set; }

    public DateTimeOffset? LastCompletedAt { get; set; }
}
