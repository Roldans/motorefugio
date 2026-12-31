namespace MotoRefugio.Web.Data.Entities;

public class City
{
    public long Id { get; set; }

    public long RegionId { get; set; }

    public string Name { get; set; } = string.Empty;

    public decimal Lat { get; set; }

    public decimal Lon { get; set; }
}
