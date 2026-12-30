namespace MotoRefugio.Web.Data.Entities;

public class LegalTextVersion
{
    public long Id { get; set; }

    public string Document { get; set; } = string.Empty;

    public string Version { get; set; } = string.Empty;

    public DateOnly PublishedOn { get; set; }
}
