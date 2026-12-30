using System.Security.Cryptography;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// Reads the test-database settings. The admin connection string is never printed or put in a message.
public static class TestEnvironment
{
    public const string SkipReason = "ConnectionStrings__Test is not set.";

    public static string? AdminConnectionString
    {
        get
        {
            var value = Environment.GetEnvironmentVariable("ConnectionStrings__Test");
            return string.IsNullOrWhiteSpace(value) ? null : value;
        }
    }

    public static bool IsAvailable => AdminConnectionString is not null;

    public static bool IsCi
        => string.Equals(Environment.GetEnvironmentVariable("CI"), "true", StringComparison.OrdinalIgnoreCase);

    // Skips locally when there is no database; fails in CI so a misconfigured pipeline cannot pass silently.
    public static void RequireDatabase()
    {
        if (IsAvailable)
        {
            return;
        }

        if (IsCi)
        {
            Assert.Fail(SkipReason + " It is required when CI=true.");
        }

        Assert.Skip(SkipReason);
    }

    public static string RuntimeSecret() => Convert.ToHexString(RandomNumberGenerator.GetBytes(24));
}
