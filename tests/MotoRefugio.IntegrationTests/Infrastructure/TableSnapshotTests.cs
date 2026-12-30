using Microsoft.EntityFrameworkCore;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

public class TableSnapshotTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<TableSnapshot> CaptureAsync()
    {
        await using var context = factory.CreateDbContext();
        return await TableSnapshot.CaptureAsync(factory.Database.ConnectionString, context.Model, Ct);
    }

    [Fact]
    public async Task Diff_IsEmptyWhenNothingChanged()
    {
        TestEnvironment.RequireDatabase();
        var before = await CaptureAsync();
        Assert.True(before.Diff(await CaptureAsync()).IsEmpty);
        await before.AssertNoChangesAsync(Ct);
    }

    [Fact]
    public async Task Diff_ReportsInsertUpdateAndDelete()
    {
        TestEnvironment.RequireDatabase();
        await using var context = factory.CreateDbContext();
        var empty = await CaptureAsync();

        var account = await new AccountBuilder(factory.Time).InsertAsync(context, Ct);
        var inserted = await CaptureAsync();
        var added = empty.Diff(inserted);
        Assert.Equal(["account"], added.Tables.Select(t => t.Table));
        Assert.Single(added.For("account")!.Added);
        Assert.Empty(added.For("account")!.Removed);
        Assert.Empty(added.For("account")!.Changed);

        account.Bike = "Synthetic 500";
        await context.SaveChangesAsync(Ct);
        var updated = await CaptureAsync();
        var change = Assert.Single(inserted.Diff(updated).For("account")!.Changed);
        Assert.Equal("bike", change.Column);
        Assert.Equal("<NULL>", change.Old);
        Assert.Equal("Synthetic 500", change.New);
        Assert.Contains("account", inserted.Diff(updated).ToString(), StringComparison.Ordinal);
        Assert.Contains("bike", inserted.Diff(updated).ToString(), StringComparison.Ordinal);

        context.Remove(account);
        await context.SaveChangesAsync(Ct);
        var removed = updated.Diff(await CaptureAsync());
        Assert.Single(removed.For("account")!.Removed);
        Assert.True(empty.Diff(await CaptureAsync()).IsEmpty);
    }

    [Fact]
    public async Task AssertNoChangesAsync_FailsOnAChangeUnlessTheTableIsIgnored()
    {
        TestEnvironment.RequireDatabase();
        await using var context = factory.CreateDbContext();
        var before = await CaptureAsync();
        var account = await new AccountBuilder(factory.Time).InsertAsync(context, Ct);
        try
        {
            await before.AssertNoChangesAsync(Ct, "account");
            await Assert.ThrowsAnyAsync<Exception>(() => before.AssertNoChangesAsync(Ct));
        }
        finally
        {
            context.Remove(account);
            await context.SaveChangesAsync(Ct);
        }
    }

    [Fact]
    public async Task Capture_CoversEveryTableOfTheModel()
    {
        TestEnvironment.RequireDatabase();
        var snapshot = await CaptureAsync();
        await using var connection = new NpgsqlConnection(factory.Database.ConnectionString);
        await connection.OpenAsync(Ct);
        await using var command = new NpgsqlCommand(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' AND table_name <> '__EFMigrationsHistory'",
            connection);
        var actual = new List<string>();
        await using var reader = await command.ExecuteReaderAsync(Ct);
        while (await reader.ReadAsync(Ct))
        {
            actual.Add(reader.GetString(0));
        }

        Assert.Equal(actual.Order(StringComparer.Ordinal), snapshot.TableNames.Order(StringComparer.Ordinal));
    }
}
