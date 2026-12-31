namespace MotoRefugio.Web.Data.Entities;

public class Listing
{
    public long Id { get; set; }

    public long HostId { get; set; }

    public long CityId { get; set; }

    public bool OffersSofa { get; set; }

    public bool OffersRoom { get; set; }

    public bool OffersTent { get; set; }

    public short MaxPeople { get; set; }

    public string HouseRules { get; set; } = string.Empty;

    public short MaxNights { get; set; }

    public bool BikeSpace { get; set; }

    public string Status { get; set; } = ListingStatuses.Pending;

    public string? RejectionReason { get; set; }
}
