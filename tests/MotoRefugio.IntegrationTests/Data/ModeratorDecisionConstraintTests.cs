using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Data;

public class ModeratorDecisionConstraintTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly DateTimeOffset DecidedAt = new(2027, 1, 15, 10, 0, 0, TimeSpan.Zero);

    private static ModeratorDecision Decision(string action, string? reason) => new()
    {
        Action = action,
        TargetLabel = Synthetic.Pseudonym(),
        Reason = reason,
        DecidedAt = DecidedAt,
    };

    [Theory]
    [InlineData(ModeratorActions.Approve)]
    [InlineData(ModeratorActions.SwitchOpen)]
    [InlineData(ModeratorActions.SwitchClose)]
    public async Task ApproveAndSwitchChanges_NeedNoReason(string action)
    {
        TestEnvironment.RequireDatabase();
        await ListingTestSupport.InsertAsync(factory, Decision(action, null));
    }

    [Theory]
    [InlineData(ModeratorActions.Reject)]
    [InlineData(ModeratorActions.RemoveListing)]
    [InlineData(ModeratorActions.RemoveReference)]
    [InlineData(ModeratorActions.DeleteUser)]
    public async Task OtherActions_NeedAWrittenReason(string action)
    {
        TestEnvironment.RequireDatabase();
        foreach (var reason in new string?[] { null, string.Empty, "  ", "\t\n" })
        {
            var ex = await ListingTestSupport.ViolationOfAsync(() => ListingTestSupport.InsertAsync(factory, Decision(action, reason)));
            Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
            Assert.Equal("ck_moderator_decision_reason", ex.ConstraintName);
        }

        await ListingTestSupport.InsertAsync(factory, Decision(action, "Breaks the community rules."));
    }

    [Theory]
    [InlineData("")]
    [InlineData("APPROVE")]
    [InlineData("ban")]
    public async Task AnUnknownAction_ViolatesTheActionCheck(string action)
    {
        TestEnvironment.RequireDatabase();
        var ex = await ListingTestSupport.ViolationOfAsync(() => ListingTestSupport.InsertAsync(factory, Decision(action, "reason")));
        Assert.Equal(PostgresErrorCodes.CheckViolation, ex.SqlState);
        Assert.Equal("ck_moderator_decision_action", ex.ConstraintName);
    }

    [Fact]
    public async Task TheSubjectHasNoForeignKey_ADecisionKeepsAnUnknownIdentifier()
    {
        TestEnvironment.RequireDatabase();
        var decision = Decision(ModeratorActions.Reject, "Breaks the community rules.");
        decision.SubjectPublicId = Guid.NewGuid();
        await ListingTestSupport.InsertAsync(factory, decision);
        await using var db = factory.CreateDbContext();
        Assert.Equal(decision.SubjectPublicId, (await db.Set<ModeratorDecision>().SingleAsync(d => d.Id == decision.Id, TestContext.Current.CancellationToken)).SubjectPublicId);
    }

    [Fact]
    public async Task TheTargetLabelIsRequired()
    {
        TestEnvironment.RequireDatabase();
        var ex = await ListingTestSupport.ViolationOfAsync(() => ListingTestSupport.InsertAsync(
            factory, new ModeratorDecision { Action = ModeratorActions.Approve, TargetLabel = null!, DecidedAt = DecidedAt }));
        Assert.Equal(PostgresErrorCodes.NotNullViolation, ex.SqlState);
    }
}
