namespace MotoRefugio.Web.Data.Entities;

public class Region
{
    public long Id { get; set; }

    public string Code { get; set; } = string.Empty;

    public string Country { get; set; } = string.Empty;

    public string NameEs { get; set; } = string.Empty;

    public string NameIt { get; set; } = string.Empty;

    public string NameEn { get; set; } = string.Empty;

    public bool IsOpen { get; set; }
}
