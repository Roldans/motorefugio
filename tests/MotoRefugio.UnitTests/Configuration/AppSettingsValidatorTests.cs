using System.Security.Cryptography;
using Microsoft.Extensions.Configuration;
using MotoRefugio.Web.Cli;
using MotoRefugio.Web.Configuration;
using Xunit;

namespace MotoRefugio.UnitTests.Configuration;

public class AppSettingsValidatorTests
{
    private static readonly string Key = Convert.ToHexString(RandomNumberGenerator.GetBytes(24));

    private static Dictionary<string, string?> Valid() => new()
    {
        ["ConnectionStrings:Main"] = "Host=db;Database=x;Username=u;Passfile=/not/a/real/file",
        ["Security:AbuseKey"] = Key,
        ["Email:Sink"] = "File",
        ["Retention:ProofDays"] = "30",
    };

    private static IReadOnlyList<string> Check(string env, Dictionary<string, string?> s, bool secrets = true)
        => AppSettingsValidator.Validate(
            AppSettings.From(new ConfigurationBuilder().AddInMemoryCollection(s).Build(), env), secrets);

    [Theory]
    [InlineData("Production")]
    [InlineData("Development")]
    public void ValidSettings_Pass(string env) => Assert.Empty(Check(env, Valid()));

    [Fact]
    public void Production_ProofDaysUnset_FailsNamingTheKey()
    {
        var s = Valid();
        s.Remove("Retention:ProofDays");
        Assert.Contains(Check("Production", s), e => e.Contains("Retention:ProofDays"));
    }

    [Fact]
    public void Development_ProofDaysUnset_Passes()
    {
        var s = Valid();
        s.Remove("Retention:ProofDays");
        Assert.Empty(Check("Development", s));
    }

    [Theory]
    [InlineData("0")]
    [InlineData("-5")]
    public void ProofDays_NotPositive_Fails(string value)
    {
        var s = Valid();
        s["Retention:ProofDays"] = value;
        Assert.Contains(Check("Development", s), e => e.Contains("Retention:ProofDays"));
    }

    [Theory]
    [InlineData("Production", false)]
    [InlineData("Testing", false)]
    [InlineData("Development", true)]
    public void OffsetDays_OnlyAllowedInDevelopment(string env, bool allowed)
    {
        var s = Valid();
        s["Clock:OffsetDays"] = "3";
        Assert.Equal(allowed, !Check(env, s).Any(e => e.Contains("Clock:OffsetDays")));
    }

    [Theory]
    [InlineData("Smtp", false)]
    [InlineData("Bogus", false)]
    [InlineData("7", false)]
    [InlineData("file", true)]
    [InlineData("Console", true)]
    [InlineData("InMemory", true)]
    public void EmailSink_MustBeKnown(string sink, bool ok)
    {
        var s = Valid();
        s["Email:Sink"] = sink;
        Assert.Equal(ok, !Check("Development", s).Any(e => e.Contains("Email:Sink")));
    }

    [Fact]
    public void EmailSink_MissingDefaultsInDevelopmentButFailsInProduction()
    {
        var s = Valid();
        s.Remove("Email:Sink");
        Assert.Empty(Check("Development", s));
        Assert.Contains(Check("Production", s), e => e.Contains("Email:Sink"));
    }

    [Fact]
    public void Secrets_RequiredInProductionAndByCheckConfig_NotAtDevelopmentStartup()
    {
        var empty = new Dictionary<string, string?>();
        Assert.Empty(Check("Development", empty, secrets: false));
        Assert.Contains(Check("Production", empty, secrets: false), e => e.Contains("ConnectionStrings:Main"));
        Assert.Contains(Check("Development", empty, secrets: true), e => e.Contains("Security:AbuseKey"));
    }

    [Fact]
    public void Errors_NeverEchoConfiguredValues()
    {
        var s = Valid();
        s["Security:AbuseKey"] = "SENTINEL-SHORT-KEY";
        s["Email:Sink"] = "SENTINEL-SINK";
        s["Clock:OffsetDays"] = "9";
        s.Remove("Retention:ProofDays");
        var errors = Check("Production", s);
        Assert.NotEmpty(errors);
        Assert.All(errors, e => Assert.DoesNotContain("SENTINEL", e));

        s["ConnectionStrings:Main"] = "   ";
        s["Jobs:RetentionMinutes"] = "abcSENTINEL";
        var more = Check("Production", s);
        Assert.Contains(more, e => e.Contains("Jobs:RetentionMinutes"));
        Assert.Contains(more, e => e.Contains("ConnectionStrings:Main"));
        Assert.All(more, e => Assert.DoesNotContain("SENTINEL", e));

        var withMain = Valid();
        withMain["ConnectionStrings:Main"] = "Host=db;Application Name=SENTINEL";
        withMain["Security:AbuseKey"] = "short";
        Assert.All(Check("Production", withMain), e => Assert.DoesNotContain("SENTINEL", e));
    }

    [Theory]
    [InlineData("Jobs:RetentionMinutes", "integer")]
    [InlineData("Jobs:RelaySeconds", "integer")]
    [InlineData("Retention:ProofDays", "integer")]
    [InlineData("Clock:OffsetDays", "integer")]
    [InlineData("Jobs:Enabled", "boolean")]
    public void UnparseableValue_IsAValidationErrorNamingTheKey(string key, string kind)
    {
        var s = Valid();
        s[key] = "abcSENTINEL";
        var errors = Check("Development", s);
        Assert.Contains($"{key} must be a valid {kind}.", errors);
        Assert.All(errors, e => Assert.DoesNotContain("SENTINEL", e));
    }

    [Fact]
    public void CheckConfig_ValidConfig_ExitsZero()
    {
        var config = new ConfigurationBuilder().AddInMemoryCollection(Valid()).Build();
        using var stdout = new StringWriter();
        using var stderr = new StringWriter();
        Assert.Equal(0, CommandRunner.Run(["check-config"], config, "Production", stdout, stderr));
        Assert.Contains("Configuration OK", stdout.ToString());
    }

    [Fact]
    public void CheckConfig_Errors_NeverContainSecretValues()
    {
        var s = Valid();
        s.Remove("Retention:ProofDays");
        var config = new ConfigurationBuilder().AddInMemoryCollection(s).Build();
        using var stdout = new StringWriter();
        using var stderr = new StringWriter();
        Assert.Equal(1, CommandRunner.Run(["check-config"], config, "Production", stdout, stderr));
        Assert.DoesNotContain("SENTINEL", stderr.ToString() + stdout);
        Assert.DoesNotContain(Key, stderr.ToString() + stdout);
    }
}
