using MotoRefugio.Web.Domain;
using Xunit;

namespace MotoRefugio.UnitTests.Domain;

public class ListingStateMachineTests
{
    private const string Reason = "Does not meet the community rules.";

    // The complete allowed set from data-model.md; everything else must be forbidden.
    private static readonly Dictionary<(ListingStatus, ListingAction), ListingStatus?> Allowed = new()
    {
        [(ListingStatus.Pending, ListingAction.Approve)] = ListingStatus.Approved,
        [(ListingStatus.Pending, ListingAction.Reject)] = ListingStatus.Rejected,
        [(ListingStatus.Approved, ListingAction.Pause)] = ListingStatus.Paused,
        [(ListingStatus.Paused, ListingAction.Resume)] = ListingStatus.Approved,
        [(ListingStatus.Approved, ListingAction.EditReviewedField)] = ListingStatus.Pending,
        [(ListingStatus.Paused, ListingAction.EditReviewedField)] = ListingStatus.Pending,
        [(ListingStatus.Rejected, ListingAction.Resubmit)] = ListingStatus.Pending,
        [(ListingStatus.Pending, ListingAction.Delete)] = null,
        [(ListingStatus.Approved, ListingAction.Delete)] = null,
        [(ListingStatus.Rejected, ListingAction.Delete)] = null,
        [(ListingStatus.Paused, ListingAction.Delete)] = null,
    };

    public static TheoryData<ListingStatus, ListingAction> Matrix()
    {
        var data = new TheoryData<ListingStatus, ListingAction>();
        foreach (var status in Enum.GetValues<ListingStatus>())
        {
            foreach (var action in Enum.GetValues<ListingAction>())
            {
                data.Add(status, action);
            }
        }

        return data;
    }

    [Theory]
    [MemberData(nameof(Matrix))]
    public void EveryStatusAndActionPair_FollowsTheTransitionTable(ListingStatus status, ListingAction action)
    {
        if (Allowed.TryGetValue((status, action), out var expected))
        {
            Assert.True(ListingStateMachine.CanApply(status, action, Reason));
            Assert.Equal(expected, ListingStateMachine.Apply(status, action, Reason));
        }
        else
        {
            Assert.False(ListingStateMachine.CanApply(status, action, Reason));
            Assert.Throws<InvalidOperationException>(() => ListingStateMachine.Apply(status, action, Reason));
        }
    }

    [Fact]
    public void TheMatrixCoversEveryPair() => Assert.Equal(16 + 12, Matrix().Count);

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    [InlineData("\t\r\n")]
    public void Reject_WithoutAWrittenReason_IsForbidden(string? reason)
    {
        Assert.False(ListingStateMachine.CanApply(ListingStatus.Pending, ListingAction.Reject, reason));
        var ex = Assert.Throws<InvalidOperationException>(() => ListingStateMachine.Apply(ListingStatus.Pending, ListingAction.Reject, reason));
        Assert.Contains("non-blank reason", ex.Message);
    }

    [Fact]
    public void Reject_WithAReason_Succeeds()
        => Assert.Equal(ListingStatus.Rejected, ListingStateMachine.Apply(ListingStatus.Pending, ListingAction.Reject, Reason));

    [Theory]
    [InlineData(ListingStatus.Pending)]
    [InlineData(ListingStatus.Approved)]
    [InlineData(ListingStatus.Rejected)]
    [InlineData(ListingStatus.Paused)]
    public void Delete_IsAllowedFromEveryStatusWithoutAReason(ListingStatus status)
    {
        Assert.True(ListingStateMachine.CanApply(status, ListingAction.Delete));
        Assert.Null(ListingStateMachine.Apply(status, ListingAction.Delete));
    }

    [Fact]
    public void ARejectedListing_CannotBeApprovedOrPausedWithoutResubmitting()
    {
        Assert.False(ListingStateMachine.CanApply(ListingStatus.Rejected, ListingAction.Approve));
        Assert.False(ListingStateMachine.CanApply(ListingStatus.Rejected, ListingAction.Pause));
    }
}
