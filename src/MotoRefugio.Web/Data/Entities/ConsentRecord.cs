namespace MotoRefugio.Web.Data.Entities;

public class ConsentRecord
{
    public long Id { get; set; }

    public long AccountId { get; set; }

    public string Kind { get; set; } = string.Empty;

    public long? LegalTextVersionId { get; set; }

    public DateTimeOffset AcceptedAt { get; set; }
}
