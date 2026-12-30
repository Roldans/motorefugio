namespace MotoRefugio.Web.Data.Entities;

public class SiteSetting
{
    public const long SingleRowId = 1;

    public long Id { get; set; }

    public bool TravellerRegistrationOpen { get; set; }
}
