namespace MotoRefugio.Web.Data.Entities;

public class EmailFailure
{
    public long Id { get; set; }

    public string TemplateId { get; set; } = string.Empty;

    public long? RecipientAccountId { get; set; }

    public short Attempts { get; set; }

    public string ErrorKind { get; set; } = string.Empty;

    public DateTimeOffset FailedAt { get; set; }
}
