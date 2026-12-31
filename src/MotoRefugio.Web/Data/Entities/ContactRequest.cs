namespace MotoRefugio.Web.Data.Entities;

public class ContactRequest
{
    public long Id { get; set; }

    public long TravellerId { get; set; }

    public long HostId { get; set; }

    public long? ListingId { get; set; }

    public DateOnly ArrivalOn { get; set; }

    public DateOnly DepartureOn { get; set; }

    public short People { get; set; }

    public string Message { get; set; } = string.Empty;

    public string State { get; set; } = ContactRequestStates.Pending;

    public DateTimeOffset SentAt { get; set; }

    public bool HostSharesEmail { get; set; }

    public bool TravellerSharesEmail { get; set; }
}
