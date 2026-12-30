using System.Net;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Configuration;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

public class AppFactoryTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    [Fact]
    public async Task Host_ServesTheHomePage()
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateClient();
        using var response = await client.GetAsync("/", Ct);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Fact]
    public void Host_RunsWithJobsOffAndTheInMemoryEmailSink()
    {
        TestEnvironment.RequireDatabase();
        Assert.False(factory.Services.GetRequiredService<IOptions<JobsOptions>>().Value.Enabled);
        Assert.Equal("InMemory", factory.Services.GetRequiredService<IOptions<EmailOptions>>().Value.Sink);
    }

    [Fact]
    public void Host_UsesTheFakeTimeProvider()
    {
        TestEnvironment.RequireDatabase();
        var time = factory.Services.GetRequiredService<TimeProvider>();
        Assert.IsType<FakeTimeProvider>(time);
        Assert.Same(factory.Time, time);
        var before = time.GetUtcNow();
        factory.Time.Advance(TimeSpan.FromHours(1));
        Assert.Equal(before.AddHours(1), time.GetUtcNow());
    }

    [Fact]
    public async Task Database_IsBuiltFromTheMigrations_WithSeedRows()
    {
        TestEnvironment.RequireDatabase();
        await using var context = factory.CreateDbContext();
        var applied = await context.Database.GetAppliedMigrationsAsync(Ct);
        Assert.Equal(context.Database.GetMigrations(), applied);
        Assert.Equal(1, await context.Set<MotoRefugio.Web.Data.Entities.SiteSetting>().CountAsync(Ct));
        Assert.Equal(4, await context.Set<MotoRefugio.Web.Data.Entities.LegalTextVersion>().CountAsync(Ct));
    }

    [Fact]
    public async Task ClassDatabases_AreIsolatedAndDroppedOnDispose()
    {
        TestEnvironment.RequireDatabase();
        var other = await TemplateDatabase.CloneAsync(Ct);
        var otherName = other.Name;
        try
        {
            Assert.NotEqual(factory.Database.Name, other.Name);
            Assert.StartsWith(TemplateDatabase.ClassPrefix, factory.Database.Name, StringComparison.Ordinal);

            await using var mine = factory.CreateDbContext();
            await new AccountBuilder(factory.Time).InsertAsync(mine, Ct);

            Assert.Equal(1, await CountAccountsAsync(factory.Database.ConnectionString));
            Assert.Equal(0, await CountAccountsAsync(other.ConnectionString));
        }
        finally
        {
            await other.DisposeAsync();
        }

        Assert.False(await DatabaseExistsAsync(otherName));
        Assert.True(await DatabaseExistsAsync(factory.Database.Name));
    }

    private static async Task<long> CountAccountsAsync(string connectionString)
    {
        await using var connection = new NpgsqlConnection(connectionString);
        await connection.OpenAsync(Ct);
        await using var command = new NpgsqlCommand("SELECT count(*) FROM account", connection);
        return (long)(await command.ExecuteScalarAsync(Ct))!;
    }

    private static async Task<bool> DatabaseExistsAsync(string name)
    {
        await using var admin = TemplateDatabase.NewAdminConnection();
        await admin.OpenAsync(Ct);
        await using var command = new NpgsqlCommand("SELECT count(*) FROM pg_database WHERE datname = @name", admin);
        command.Parameters.AddWithValue("name", name);
        return (long)(await command.ExecuteScalarAsync(Ct))! == 1;
    }
}
