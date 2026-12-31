using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Listings;

/// <summary>Maps the stored status text to the state-machine enum and back.</summary>
public static class ListingStatusMap
{
    public static ListingStatus? Parse(string? status) => status switch
    {
        ListingStatuses.Pending => ListingStatus.Pending,
        ListingStatuses.Approved => ListingStatus.Approved,
        ListingStatuses.Rejected => ListingStatus.Rejected,
        ListingStatuses.Paused => ListingStatus.Paused,
        _ => null,
    };

    public static string ToText(ListingStatus status) => status switch
    {
        ListingStatus.Pending => ListingStatuses.Pending,
        ListingStatus.Approved => ListingStatuses.Approved,
        ListingStatus.Rejected => ListingStatuses.Rejected,
        ListingStatus.Paused => ListingStatuses.Paused,
        _ => throw new ArgumentOutOfRangeException(nameof(status)),
    };
}
