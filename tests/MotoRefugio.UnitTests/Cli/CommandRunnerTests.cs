using System.Security.Cryptography;
using Microsoft.Extensions.Configuration;
using MotoRefugio.Web.Cli;
using Xunit;

namespace MotoRefugio.UnitTests.Cli;

public class CommandRunnerTests
{
    private static (int Code, string Out, string Err) Run(string environment, Dictionary<string, string?>? settings, params string[] args)
    {
        var config = new ConfigurationBuilder().AddInMemoryCollection(settings ?? []).Build();
        using var stdout = new StringWriter();
        using var stderr = new StringWriter();
        var code = CommandRunner.Run(args, config, environment, stdout, stderr);
        return (code, stdout.ToString(), stderr.ToString());
    }

    [Fact]
    public void UnknownVerb_ExitsNonZeroAndListsVerbs()
    {
        var r = Run("Development", null, "frobnicate");
        Assert.Equal(CommandRunner.UnknownVerb, r.Code);
        foreach (var verb in CommandRunner.VerbNames)
        {
            Assert.Contains(verb, r.Err);
        }
    }

    [Theory]
    [InlineData("load-cities", "cities.csv")]
    public void KnownVerbs_ReachTheirHandler(params string[] args)
    {
        var r = Run("Development", null, args);
        Assert.Equal(CommandRunner.NotImplemented, r.Code);
        Assert.Contains("not implemented yet", r.Err);
        Assert.DoesNotContain("example.invalid", r.Err);
    }

    [Theory]
    [InlineData("Production")]
    [InlineData("production")]
    [InlineData("Prod")]
    [InlineData("Staging")]
    [InlineData("")]
    public void SeedSynthetic_OutsideDevelopment_RefusesBeforeReadingConfigOrTheDatabase(string environment)
    {
        var settings = new Dictionary<string, string?>
        {
            ["ConnectionStrings:Main"] = "Host=127.0.0.1;Port=1;Database=x;Username=SENTINELUSER;Timeout=1;Command Timeout=1",
        };
        var r = Run(environment, settings, "seed-synthetic");
        Assert.Equal(CommandRunner.Refused, r.Code);
        Assert.Contains("refuses to run in Production", r.Err);
        Assert.DoesNotContain("SENTINEL", r.Err + r.Out);
        Assert.Equal(CommandRunner.Refused, Run(environment, null, "seed-synthetic").Code);
    }

    [Theory]
    [InlineData("seed-synthetic")]
    [InlineData("set-moderator", "someone@example.invalid")]
    public void DatabaseVerbs_WithoutAConnectionString_ExitOneNamingTheKey(params string[] args)
    {
        var r = Run("Development", null, args);
        Assert.Equal(CommandRunner.ConfigInvalid, r.Code);
        Assert.Contains("ConnectionStrings:Main is required.", r.Err);
    }

    [Theory]
    [InlineData("seed-synthetic")]
    [InlineData("set-moderator", "someone@example.invalid")]
    public void DatabaseVerbs_WithAnUnreachableDatabase_ExitWithDatabaseErrorAndDoNotEchoTheSettings(params string[] args)
    {
        var settings = new Dictionary<string, string?>
        {
            ["ConnectionStrings:Main"] = "Host=127.0.0.1;Port=1;Database=x;Username=SENTINELUSER;Timeout=1;Command Timeout=1",
        };
        var r = Run("Development", settings, args);
        Assert.Equal(CommandRunner.DatabaseError, r.Code);
        Assert.DoesNotContain("SENTINEL", r.Err + r.Out);
        Assert.DoesNotContain("127.0.0.1", r.Err + r.Out);
        Assert.DoesNotContain("example.invalid", r.Err + r.Out);
    }

    [Fact]
    public void SeedSynthetic_AcceptsOnlySyntheticAddresses()
    {
        Assert.Equal("rider@example.invalid", SeedSynthetic.RequireSynthetic("rider@example.invalid"));
        Assert.Equal("rider@example.invalid", SeedSynthetic.Address("rider"));
        Assert.Throws<ArgumentException>(() => SeedSynthetic.RequireSynthetic("rider" + "@" + "example.com"));
        Assert.Throws<ArgumentException>(() => SeedSynthetic.RequireSynthetic("rider@example.invalid" + ".org"));
        Assert.Throws<ArgumentException>(() => SeedSynthetic.RequireSynthetic("@example.invalid"));
        Assert.Throws<ArgumentException>(() => SeedSynthetic.RequireSynthetic("a" + "@" + "b.invalid@example.invalid"));
        Assert.Throws<ArgumentException>(() => SeedSynthetic.RequireSynthetic(string.Empty));
    }

    [Fact]
    public void RunJobRelay_IsNotImplementedAndNamesTheTask()
    {
        var r = Run("Development", null, "run-job", "relay");
        Assert.Equal(CommandRunner.NotImplemented, r.Code);
        Assert.Contains("T086", r.Err);
    }

    [Fact]
    public void RunJobRetention_WithoutAConnectionString_ExitsOneNamingTheKey()
    {
        var r = Run("Development", null, "run-job", "retention");
        Assert.Equal(CommandRunner.ConfigInvalid, r.Code);
        Assert.Contains("ConnectionStrings:Main", r.Err);
    }

    [Fact]
    public void RunJobRetention_WithAnUnreachableDatabase_ExitsWithDatabaseErrorAndDoesNotEchoTheSettings()
    {
        var settings = new Dictionary<string, string?>
        {
            ["ConnectionStrings:Main"] = "Host=127.0.0.1;Port=1;Database=x;Username=SENTINELUSER;Timeout=1;Command Timeout=1",
        };
        var r = Run("Development", settings, "run-job", "retention");
        Assert.Equal(CommandRunner.DatabaseError, r.Code);
        Assert.DoesNotContain("SENTINEL", r.Err + r.Out);
        Assert.DoesNotContain("127.0.0.1", r.Err + r.Out);
    }

    [Fact]
    public void Migrate_WithoutAConnectionString_ExitsOneNamingTheKey()
    {
        var r = Run("Development", null, "migrate");
        Assert.Equal(CommandRunner.ConfigInvalid, r.Code);
        Assert.Contains("ConnectionStrings:Main is required.", r.Err);
    }

    [Fact]
    public void Migrate_WithAnUnreachableDatabase_ExitsWithDatabaseErrorAndDoesNotEchoTheSettings()
    {
        var settings = new Dictionary<string, string?>
        {
            ["ConnectionStrings:Main"] = "Host=127.0.0.1;Port=1;Database=x;Username=SENTINELUSER;Timeout=1;Command Timeout=1",
        };
        var r = Run("Development", settings, "migrate");
        Assert.Equal(CommandRunner.DatabaseError, r.Code);
        Assert.DoesNotContain("SENTINEL", r.Err + r.Out);
        Assert.DoesNotContain("127.0.0.1", r.Err + r.Out);
    }

    [Theory]
    [InlineData("run-job")]
    [InlineData("run-job", "other")]
    [InlineData("set-moderator")]
    [InlineData("load-cities")]
    [InlineData("migrate", "extra")]
    public void BadArguments_ExitWithUsageError(params string[] args)
        => Assert.Equal(CommandRunner.Usage, Run("Development", null, args).Code);

    [Fact]
    public void CheckConfig_ReachesTheValidator()
    {
        var bad = Run("Production", null, "check-config");
        Assert.Equal(CommandRunner.ConfigInvalid, bad.Code);
        Assert.Contains("Retention:ProofDays", bad.Err);
    }

    [Fact]
    public void CheckConfig_WithAnOptionAfterTheVerb_IsAUsageError()
        => Assert.Equal(CommandRunner.Usage, Run("Development", null, "check-config", "--X=1").Code);

    [Theory]
    [InlineData("Jobs:RetentionMinutes")]
    [InlineData("Jobs:Enabled")]
    [InlineData("Clock:OffsetDays")]
    [InlineData("Retention:ProofDays")]
    public void CheckConfig_UnparseableValue_ExitsOneNamingTheKeyWithoutTheValue(string key)
    {
        var settings = new Dictionary<string, string?>
        {
            ["ConnectionStrings:Main"] = "Host=db;Database=x",
            ["Security:AbuseKey"] = Convert.ToHexString(RandomNumberGenerator.GetBytes(24)),
            ["Email:Sink"] = "File",
            [key] = "abcSENTINEL",
        };
        var r = Run("Development", settings, "check-config");
        Assert.Equal(CommandRunner.ConfigInvalid, r.Code);
        Assert.Contains(key, r.Err);
        Assert.DoesNotContain("SENTINEL", r.Err + r.Out);
    }

    [Theory]
    [InlineData("--urls", false)]
    [InlineData("/x", false)]
    [InlineData("a=b", false)]
    [InlineData("migrate", true)]
    public void IsVerb_DistinguishesVerbsFromHostArguments(string first, bool expected)
        => Assert.Equal(expected, CommandRunner.IsVerb([first]));
}
