using System.Security.Cryptography;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Jobs;
using Xunit;

namespace MotoRefugio.IntegrationTests.Jobs;

public static class RetentionTestSupport
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    public static async Task<RetentionRunResult> RunAsync(AppFactory factory)
    {
        using var scope = factory.Services.CreateScope();
        return await scope.ServiceProvider.GetRequiredService<IRetentionJob>().RunOnceAsync(Ct);
    }

    public static async Task<long> AddAbuseEntryAsync(AppFactory factory, DateTimeOffset createdAt)
    {
        await using var db = factory.CreateDbContext();
        var row = new AbuseLogEntry { Kind = "signin_request", KeyHash = RandomNumberGenerator.GetBytes(32), CreatedAt = createdAt };
        db.Set<AbuseLogEntry>().Add(row);
        await db.SaveChangesAsync(Ct);
        return row.Id;
    }

    public static async Task<long> AddEmailFailureAsync(AppFactory factory, DateTimeOffset failedAt, long? accountId = null)
    {
        await using var db = factory.CreateDbContext();
        var row = new EmailFailure
        {
            TemplateId = "E01_magic_link",
            RecipientAccountId = accountId,
            Attempts = 4,
            ErrorKind = "timeout",
            FailedAt = failedAt,
        };
        db.Set<EmailFailure>().Add(row);
        await db.SaveChangesAsync(Ct);
        return row.Id;
    }

    public static async Task<long> AddLinkAsync(
        AppFactory factory, Account account, DateTimeOffset expiresAt, DateTimeOffset? usedAt = null)
    {
        await using var db = factory.CreateDbContext();
        var row = new SignInLink
        {
            Kind = SignInKinds.EmailLink,
            TokenHash = RandomNumberGenerator.GetBytes(32),
            AccountId = account.Id,
            TargetPath = "/",
            ExpiresAt = expiresAt,
            UsedAt = usedAt,
        };
        db.Set<SignInLink>().Add(row);
        await db.SaveChangesAsync(Ct);
        return row.Id;
    }

    public static async Task<string> AddSessionAsync(AppFactory factory, Account account, DateTimeOffset expiresAt)
    {
        await using var db = factory.CreateDbContext();
        var row = new Session
        {
            Key = Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)).TrimEnd('=').Replace('+', '-').Replace('/', '_'),
            AccountId = account.Id,
            SignInKind = SignInKinds.Magic,
            Ticket = RandomNumberGenerator.GetBytes(16),
            ExpiresAt = expiresAt,
        };
        db.Set<Session>().Add(row);
        await db.SaveChangesAsync(Ct);
        return row.Key;
    }

    public static async Task<bool> ExistsAbuseAsync(AppFactory factory, long id)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<AbuseLogEntry>().AnyAsync(e => e.Id == id, Ct);
    }

    public static async Task<bool> ExistsFailureAsync(AppFactory factory, long id)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<EmailFailure>().AnyAsync(e => e.Id == id, Ct);
    }

    public static async Task<bool> ExistsLinkAsync(AppFactory factory, long id)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<SignInLink>().AnyAsync(e => e.Id == id, Ct);
    }

    public static async Task<bool> ExistsSessionAsync(AppFactory factory, string key)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Session>().AnyAsync(e => e.Key == key, Ct);
    }

    public static async Task<JobLease?> LeaseAsync(AppFactory factory, string job)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<JobLease>().AsNoTracking().FirstOrDefaultAsync(l => l.JobName == job, Ct);
    }

    public static async Task DeleteLeaseAsync(AppFactory factory, string job)
    {
        await using var db = factory.CreateDbContext();
        await db.Set<JobLease>().Where(l => l.JobName == job).ExecuteDeleteAsync(Ct);
    }
}
