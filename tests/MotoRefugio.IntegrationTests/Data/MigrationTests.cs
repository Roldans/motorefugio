using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using Microsoft.Extensions.Configuration;
using MotoRefugio.Web.Cli;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Data;

public class MigrationTests
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static int Migrate(TestDatabase db, out string stdout, out string stderr)
    {
        var config = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?> { ["ConnectionStrings:Main"] = db.ConnectionString })
            .Build();
        using var outWriter = new StringWriter();
        using var errWriter = new StringWriter();
        var code = CommandRunner.Run(["migrate"], config, "Development", outWriter, errWriter);
        stdout = outWriter.ToString();
        stderr = errWriter.ToString();
        return code;
    }

    private static async Task<TestDatabase> NewMigratedDatabaseAsync()
    {
        var db = await TestDatabase.CreateAsync(Ct);
        Assert.SkipWhen(db is null, "ConnectionStrings__Test is not set.");
        var database = db!;
        Assert.Equal(CommandRunner.Ok, Migrate(database, out _, out var err));
        Assert.Equal(string.Empty, err);
        return database;
    }

    [Fact]
    public async Task Migrate_CreatesTheSnakeCaseTables()
    {
        await using var db = await NewMigratedDatabaseAsync();
        foreach (var table in new[]
        {
            "account", "site_setting", "job_lease", "abuse_log_entry",
            "legal_text_version", "consent_record", "data_protection_key", "email_failure",
            "region", "city", "listing", "moderator_decision", "contact_request", "stay_record", "block",
        })
        {
            Assert.Equal(1L, await db.ScalarAsync<long>(
                $"SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name = '{table}'", Ct));
        }

        Assert.Equal(0L, await db.ScalarAsync<long>(
            "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public' AND table_name <> '__EFMigrationsHistory' AND column_name <> lower(column_name)", Ct));
        Assert.Equal(0L, await db.ScalarAsync<long>(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name <> '__EFMigrationsHistory' AND table_name <> lower(table_name)", Ct));
    }

    [Fact]
    public async Task Migrate_CreatesUniqueCaseInsensitiveIndexesOnAccount()
    {
        await using var db = await NewMigratedDatabaseAsync();
        foreach (var column in new[] { "email", "pseudonym" })
        {
            var definition = await db.ScalarAsync<string>(
                $"SELECT indexdef FROM pg_indexes WHERE tablename = 'account' AND indexdef ILIKE '%UNIQUE%lower(({column})::text)%'", Ct);
            Assert.NotNull(definition);
        }

        const string insert =
            "INSERT INTO account (public_id, email, pseudonym, languages, interface_language, is_traveller, is_moderator, last_activity_on, notifications_opt_out) " +
            "VALUES (gen_random_uuid(), '{0}', '{1}', ARRAY['es'], 'es', false, false, DATE '2026-12-30', false)";
        await db.ExecuteAsync(string.Format(System.Globalization.CultureInfo.InvariantCulture, insert, "Rider@example.invalid", "Rider One"), Ct);

        var emailDuplicate = await Assert.ThrowsAsync<PostgresException>(() => db.ExecuteAsync(
            string.Format(System.Globalization.CultureInfo.InvariantCulture, insert, "RIDER@example.invalid", "Other Rider"), Ct));
        Assert.Equal(PostgresErrorCodes.UniqueViolation, emailDuplicate.SqlState);

        var pseudonymDuplicate = await Assert.ThrowsAsync<PostgresException>(() => db.ExecuteAsync(
            string.Format(System.Globalization.CultureInfo.InvariantCulture, insert, "other@example.invalid", "RIDER ONE"), Ct));
        Assert.Equal(PostgresErrorCodes.UniqueViolation, pseudonymDuplicate.SqlState);
    }

    [Fact]
    public async Task Migrate_SeedsOneClosedSiteSetting()
    {
        await using var db = await NewMigratedDatabaseAsync();
        Assert.Equal(1L, await db.ScalarAsync<long>("SELECT count(*) FROM site_setting", Ct));
        Assert.False(await db.ScalarAsync<bool>("SELECT traveller_registration_open FROM site_setting WHERE id = 1", Ct));
        await Assert.ThrowsAsync<PostgresException>(() => db.ExecuteAsync(
            "INSERT INTO site_setting (id, traveller_registration_open) VALUES (2, true)", Ct));
    }

    [Fact]
    public async Task Migrate_SeedsFourDraftLegalTexts_AndLaterInsertsSucceed()
    {
        await using var db = await NewMigratedDatabaseAsync();
        Assert.Equal(4L, await db.ScalarAsync<long>(
            "SELECT count(*) FROM legal_text_version WHERE version = 'draft' AND document IN ('privacy_notice', 'cookie_notice', 'terms', 'community_rules')", Ct));

        await db.ExecuteAsync(
            "INSERT INTO legal_text_version (document, version, published_on) VALUES ('terms', '2027-01-15', DATE '2027-01-15')", Ct);
        Assert.Equal(5L, await db.ScalarAsync<long>("SELECT count(*) FROM legal_text_version", Ct));
    }

    [Fact]
    public async Task Migrate_RunTwice_IsANoOp()
    {
        await using var db = await NewMigratedDatabaseAsync();
        Assert.Equal(CommandRunner.Ok, Migrate(db, out var stdout, out _));
        Assert.Contains("Migrations applied", stdout);
        Assert.Equal(1L, await db.ScalarAsync<long>("SELECT count(*) FROM site_setting", Ct));
        Assert.Equal(4L, await db.ScalarAsync<long>("SELECT count(*) FROM legal_text_version", Ct));
    }

    [Fact]
    public async Task Migrate_FromThePreviousSchema_AddsTheCityAndListingTables()
    {
        var db = await TestDatabase.CreateAsync(Ct);
        Assert.SkipWhen(db is null, "ConnectionStrings__Test is not set.");
        await using var database = db!;
        await using (var context = new Web.Data.AppDbContext(
            new DbContextOptionsBuilder<Web.Data.AppDbContext>().UseNpgsql(database.ConnectionString).Options))
        {
            context.GetService<IMigrator>().Migrate("20261231000852_AddEmailFailure");
        }

        Assert.Equal(0L, await database.ScalarAsync<long>(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name IN ('region', 'city', 'listing', 'moderator_decision')", Ct));

        Assert.Equal(CommandRunner.Ok, Migrate(database, out _, out var err));
        Assert.Equal(string.Empty, err);
        Assert.Equal(4L, await database.ScalarAsync<long>(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name IN ('region', 'city', 'listing', 'moderator_decision')", Ct));
        Assert.Equal(2L, await database.ScalarAsync<long>(
            "SELECT count(*) FROM \"__EFMigrationsHistory\" WHERE \"MigrationId\" LIKE '%\\_AddRegionCity' OR \"MigrationId\" LIKE '%\\_AddListingAndModeratorDecision'", Ct));
    }

    [Fact]
    public async Task Migrate_FromThePreviousSchema_AddsTheRequestStayAndBlockTables()
    {
        var db = await TestDatabase.CreateAsync(Ct);
        Assert.SkipWhen(db is null, "ConnectionStrings__Test is not set.");
        await using var database = db!;
        await using (var context = new Web.Data.AppDbContext(
            new DbContextOptionsBuilder<Web.Data.AppDbContext>().UseNpgsql(database.ConnectionString).Options))
        {
            context.GetService<IMigrator>().Migrate("20261231034421_AddListingAndModeratorDecision");
        }

        const string tables = "table_name IN ('contact_request', 'stay_record', 'block')";
        Assert.Equal(0L, await database.ScalarAsync<long>(
            $"SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND {tables}", Ct));

        Assert.Equal(CommandRunner.Ok, Migrate(database, out _, out var err));
        Assert.Equal(string.Empty, err);
        Assert.Equal(3L, await database.ScalarAsync<long>(
            $"SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND {tables}", Ct));
        Assert.Equal(1L, await database.ScalarAsync<long>(
            "SELECT count(*) FROM \"__EFMigrationsHistory\" WHERE \"MigrationId\" LIKE '%\\_AddContactRequestStayRecordBlock'", Ct));
    }
}
