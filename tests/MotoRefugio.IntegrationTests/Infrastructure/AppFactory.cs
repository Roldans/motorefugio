using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.TestHost;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Data;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// One host and one cloned database per test class (use as IClassFixture<AppFactory>).
public class AppFactory : WebApplicationFactory<Program>, IAsyncLifetime
{
    private ClassDatabase? _database;

    public FakeTimeProvider Time { get; } = new(new DateTimeOffset(2027, 1, 15, 10, 0, 0, TimeSpan.Zero));

    public bool DatabaseAvailable => TestEnvironment.IsAvailable;

    public ClassDatabase Database => _database
        ?? throw new InvalidOperationException("The class database is not available; call TestEnvironment.RequireDatabase() first.");

    public async ValueTask InitializeAsync()
    {
        if (DatabaseAvailable)
        {
            _database = await TemplateDatabase.CloneAsync(TestContext.Current.CancellationToken);
        }
    }

    public AppDbContext CreateDbContext()
    {
        var options = new DbContextOptionsBuilder<AppDbContext>().UseNpgsql(Database.ConnectionString).Options;
        return new AppDbContext(options);
    }

    public FormClient CreateFormClient() => new(this);

    public override async ValueTask DisposeAsync()
    {
        try
        {
            await base.DisposeAsync();
        }
        finally
        {
            GC.SuppressFinalize(this);
            await DropDatabaseBestEffortAsync();
        }
    }

    // Best effort: the next run's leftover sweep under the exclusive lock removes any mr_cls_* database left behind.
    private async Task DropDatabaseBestEffortAsync()
    {
        if (_database is null)
        {
            return;
        }

        try
        {
            await _database.DisposeAsync();
        }
        catch (Exception ex) when (ex is NpgsqlException or InvalidOperationException)
        {
        }
    }

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        // Database throws when unavailable; safe because every test calls RequireDatabase() before using the factory.
        builder.UseSetting("ConnectionStrings:Main", Database.ConnectionString);
        builder.UseSetting("Jobs:Enabled", "false");
        builder.UseSetting("Email:Sink", "InMemory");
        builder.UseSetting("Security:AbuseKey", TestEnvironment.RuntimeSecret());
        builder.UseSetting("Email:PublicBaseUrl", "https://localhost");
        builder.UseSetting("Email:ContactAddress", "contact@example.invalid");
        builder.ConfigureTestServices(services =>
        {
            services.RemoveAll<TimeProvider>();
            services.AddSingleton<TimeProvider>(Time);
        });
    }
}
