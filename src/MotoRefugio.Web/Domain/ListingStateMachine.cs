namespace MotoRefugio.Web.Domain;

public enum ListingStatus
{
    Pending,
    Approved,
    Rejected,
    Paused,
}

public enum ListingAction
{
    /// <summary>Moderator: pending to approved.</summary>
    Approve,

    /// <summary>Moderator: pending to rejected, with a written reason.</summary>
    Reject,

    /// <summary>Host: approved to paused.</summary>
    Pause,

    /// <summary>Host: paused to approved, with no review.</summary>
    Resume,

    /// <summary>Host edited the city or the house rules of an approved or paused listing (FR-015): back to pending.</summary>
    EditReviewedField,

    /// <summary>Host edited and resubmitted a rejected listing: back to pending.</summary>
    Resubmit,

    /// <summary>Host deletion, account deletion or moderator removal: allowed from any status.</summary>
    Delete,
}

/// <summary>
/// The listing life cycle of data-model.md "State transitions". Pure: no storage, no clock. Who may perform an
/// action (host or moderator) is the caller's rule, not this class's.
/// </summary>
public static class ListingStateMachine
{
    public static bool CanApply(ListingStatus status, ListingAction action, string? reason = null)
        => Next(status, action, reason) is not Forbidden;

    /// <summary>The status after the action, or <c>null</c> when the listing is deleted.</summary>
    /// <exception cref="InvalidOperationException">The transition is forbidden, or a reject has no reason.</exception>
    public static ListingStatus? Apply(ListingStatus status, ListingAction action, string? reason = null)
    {
        var next = Next(status, action, reason);
        if (next is Forbidden)
        {
            if (action == ListingAction.Reject && status == ListingStatus.Pending)
            {
                throw new InvalidOperationException("Rejecting a listing requires a non-blank reason.");
            }

            throw new InvalidOperationException($"A {status} listing cannot take the action {action}.");
        }

        return next is Deleted ? null : (ListingStatus)(int)next;
    }

    private const int Forbidden = -1;
    private const int Deleted = -2;

    private static int Next(ListingStatus status, ListingAction action, string? reason) => (status, action) switch
    {
        (ListingStatus.Pending, ListingAction.Approve) => (int)ListingStatus.Approved,
        (ListingStatus.Pending, ListingAction.Reject) when !string.IsNullOrWhiteSpace(reason) => (int)ListingStatus.Rejected,
        (ListingStatus.Approved, ListingAction.Pause) => (int)ListingStatus.Paused,
        (ListingStatus.Paused, ListingAction.Resume) => (int)ListingStatus.Approved,
        // EditReviewedField on a pending listing is not a transition in data-model.md: callers (T055) treat editing
        // a pending listing as staying pending and do not call Apply.
        (ListingStatus.Approved or ListingStatus.Paused, ListingAction.EditReviewedField) => (int)ListingStatus.Pending,
        (ListingStatus.Rejected, ListingAction.Resubmit) => (int)ListingStatus.Pending,
        (_, ListingAction.Delete) => Deleted,
        _ => Forbidden,
    };
}
