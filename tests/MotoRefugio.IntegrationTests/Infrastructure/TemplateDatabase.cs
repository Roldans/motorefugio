using Npgsql;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// One migrated template database per test run; each test class clones it. Names are generated, never input.
public static class TemplateDatabase
{
    public const string TemplateName = "motorefugio_test_template";
    public const string ClassPrefix = "mr_cls_";

    private const long LockKey = 7_016_000_001;
    private const int LockWaitSeconds = 600;
    private const int CloneAttempts = 5;
    private const string ObjectInUse = "55006";

    private static readonly Lazy<Task> Built = new(BuildAsync);
    private static NpgsqlConnection? _lockConnection;

    public static Task EnsureAsync() => Built.Value;

    public static NpgsqlConnection NewAdminConnection()
    {
        var admin = TestEnvironment.AdminConnectionString
            ?? throw new InvalidOperationException(TestEnvironment.SkipReason);
        var builder = new NpgsqlConnectionStringBuilder(admin) { Pooling = false, CommandTimeout = 120 };
        return new NpgsqlConnection(builder.ConnectionString);
    }

    public static string ConnectionStringFor(string database)
    {
        var admin = TestEnvironment.AdminConnectionString
            ?? throw new InvalidOperationException(TestEnvironment.SkipReason);
        return new NpgsqlConnectionStringBuilder(admin) { Database = database }.ConnectionString;
    }

    public static async Task<ClassDatabase> CloneAsync(CancellationToken ct)
    {
        await EnsureAsync();
        var name = ClassPrefix + Guid.NewGuid().ToString("N");
        for (var attempt = 1; ; attempt++)
        {
            try
            {
                await using var admin = NewAdminConnection();
                await admin.OpenAsync(ct);
                await ExecuteAsync(admin, $"CREATE DATABASE {Quote(name)} TEMPLATE {Quote(TemplateName)}", ct);
                break;
            }
            catch (PostgresException ex) when (ex.SqlState == ObjectInUse && attempt < CloneAttempts)
            {
                await Task.Delay(TimeSpan.FromMilliseconds(200 * attempt), ct);
            }
        }

        return new ClassDatabase(name, ConnectionStringFor(name));
    }

    internal static string Quote(string identifier) => "\"" + identifier.Replace("\"", "\"\"", StringComparison.Ordinal) + "\"";

    internal static async Task DropAsync(string name)
    {
        using (var own = new NpgsqlConnection(ConnectionStringFor(name)))
        {
            NpgsqlConnection.ClearPool(own);
        }

        await using var admin = NewAdminConnection();
        await admin.OpenAsync();
        await ExecuteAsync(admin, $"DROP DATABASE IF EXISTS {Quote(name)} WITH (FORCE)", CancellationToken.None);
    }

    // Cross-process protocol: the build holds the exclusive advisory lock, then trades it for a shared lock kept on
    // a dedicated connection until the process exits. A second run therefore waits (up to LockWaitSeconds) in its
    // build until every earlier run has finished, instead of dropping that run's databases.
    private static async Task BuildAsync()
    {
        var lockConnection = NewAdminConnection();
        try
        {
            await lockConnection.OpenAsync();
            await ExecuteAsync(lockConnection, $"SET lock_timeout = '{LockWaitSeconds}s'", CancellationToken.None);
            await using (var acquire = new NpgsqlCommand($"SELECT pg_advisory_lock({LockKey})", lockConnection) { CommandTimeout = LockWaitSeconds + 30 })
            {
                await acquire.ExecuteNonQueryAsync();
            }

            _lockConnection = lockConnection;
            await BuildTemplateAsync(lockConnection);
        }
        catch
        {
            _lockConnection = null;
            await lockConnection.DisposeAsync();
            throw;
        }
    }

    private static async Task BuildTemplateAsync(NpgsqlConnection lockConnection)
    {
        // Exclusive lock held: no other run is live, so leftovers are safe to force-drop.
        await using var admin = NewAdminConnection();
        await admin.OpenAsync();
        await DropLeftoverClassDatabasesAsync(admin);
        await ExecuteAsync(admin, $"DROP DATABASE IF EXISTS {Quote(TemplateName)} WITH (FORCE)", CancellationToken.None);
        await ExecuteAsync(admin, $"CREATE DATABASE {Quote(TemplateName)}", CancellationToken.None);
        var templateConnection = ConnectionStringFor(TemplateName);
        Web.Data.DatabaseMigrator.Migrate(templateConnection);
        using (var template = new NpgsqlConnection(templateConnection))
        {
            NpgsqlConnection.ClearPool(template);
        }

        await ExecuteAsync(lockConnection, $"SELECT pg_advisory_lock_shared({LockKey})", CancellationToken.None);
        await ExecuteAsync(lockConnection, $"SELECT pg_advisory_unlock({LockKey})", CancellationToken.None);
    }

    private static async Task DropLeftoverClassDatabasesAsync(NpgsqlConnection admin)
    {
        var names = new List<string>();
        await using (var command = new NpgsqlCommand("SELECT datname FROM pg_database WHERE datname LIKE 'mr\\_cls\\_%'", admin))
        await using (var reader = await command.ExecuteReaderAsync())
        {
            while (await reader.ReadAsync())
            {
                names.Add(reader.GetString(0));
            }
        }

        foreach (var name in names)
        {
            await ExecuteAsync(admin, $"DROP DATABASE IF EXISTS {Quote(name)} WITH (FORCE)", CancellationToken.None);
        }
    }

    private static async Task ExecuteAsync(NpgsqlConnection connection, string sql, CancellationToken ct)
    {
        await using var command = new NpgsqlCommand(sql, connection);
        await command.ExecuteNonQueryAsync(ct);
    }
}

public sealed class ClassDatabase(string name, string connectionString) : IAsyncDisposable
{
    public string Name { get; } = name;

    public string ConnectionString { get; } = connectionString;

    public ValueTask DisposeAsync() => new(TemplateDatabase.DropAsync(Name));
}
