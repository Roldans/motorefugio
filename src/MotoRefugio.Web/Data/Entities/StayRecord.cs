namespace MotoRefugio.Web.Data.Entities;

public class StayRecord
{
    public long Id { get; set; }

    public long HostId { get; set; }

    public long TravellerId { get; set; }

    public DateOnly ArrivalOn { get; set; }

    public DateOnly DepartureOn { get; set; }

    public DateOnly? InvitedOn { get; set; }
}
