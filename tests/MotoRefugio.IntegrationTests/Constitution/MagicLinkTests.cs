using System.Net;
using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// Sign-in is passwordless and a link is good for one use within 15 minutes.
[Trait("Category", "Constitution")]
public partial class MagicLinkTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const string PasswordNamePattern = "pass(word|wd)|pwd|passphrase";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private FormClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateFormClient();
    }

    private async Task<ConsumeResult> ConsumeAsync(string token)
    {
        using var scope = factory.Services.CreateScope();
        return await scope.ServiceProvider.GetRequiredService<SignInLinkService>().ConsumeAsync(token, Ct);
    }

    [Fact]
    public async Task ALink_WorksOnce_ThenTheSecondUseSignsNoOneIn()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var token = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.Magic);
        using var first = Client();
        using var second = Client();

        using var used = await first.GetAsync("/s/" + token, Ct);
        using var reused = await second.GetAsync("/s/" + token, Ct);

        Assert.Equal(HttpStatusCode.Redirect, used.StatusCode);
        Assert.NotNull(AuthTestSupport.SessionCookie(used));
        Assert.Equal(HttpStatusCode.OK, reused.StatusCode);
        Assert.Null(AuthTestSupport.SessionCookie(reused));
        Assert.False(await AuthTestSupport.IsSignedInAsync(second));
        Assert.Single(await AuthTestSupport.SessionsAsync(factory, account.Id));
    }

    [Fact]
    public async Task ParallelUses_OfOneLink_SucceedExactlyOnce()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var token = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.Magic);

        var results = await Task.WhenAll(Enumerable.Range(0, 12).Select(_ => Task.Run(() => ConsumeAsync(token), Ct)));

        Assert.Equal(1, results.Count(r => r.Succeeded));
    }

    [Fact]
    public async Task MagicLink_IsAcceptedAt14m59s_AndRejectedAt15m01s()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var accepted = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.Magic);
        var rejected = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.Magic);

        factory.Time.Advance(TimeSpan.FromMinutes(14) + TimeSpan.FromSeconds(59));
        Assert.True((await ConsumeAsync(accepted)).Succeeded);

        factory.Time.Advance(TimeSpan.FromSeconds(2));
        Assert.False((await ConsumeAsync(rejected)).Succeeded);
        using var client = Client();
        using var page = await client.GetAsync("/s/" + rejected, Ct);
        Assert.Equal(HttpStatusCode.OK, page.StatusCode);
        Assert.Null(AuthTestSupport.SessionCookie(page));
    }

    [Fact]
    public async Task AnUnknownOrMalformedToken_ShowsThePageAndSignsNoOneIn()
    {
        using var client = Client();
        foreach (var token in new[] { "sample", MotoRefugio.Web.Domain.Tokens.NewToken() })
        {
            using var response = await client.GetAsync("/s/" + token, Ct);
            Assert.Equal(HttpStatusCode.OK, response.StatusCode);
            Assert.Null(AuthTestSupport.SessionCookie(response));
            Assert.Contains("no-store", response.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        }
    }

    [Fact]
    public async Task NoPageOfTheSite_OffersAPasswordInput()
    {
        TestEnvironment.RequireDatabase();
        var problems = new List<string>();
        var urls = RouteCrawler.BuildGetUrls(factory.Services, problems);
        Assert.Empty(problems);
        using var client = factory.CreateClient(new Microsoft.AspNetCore.Mvc.Testing.WebApplicationFactoryClientOptions { AllowAutoRedirect = false, BaseAddress = new Uri("https://localhost") });
        var inputs = 0;
        var offenders = new List<string>();

        foreach (var url in urls)
        {
            using var response = await client.GetAsync(url, Ct);
            if (response.Content.Headers.ContentType?.MediaType != "text/html")
            {
                continue;
            }

            var html = await response.Content.ReadAsStringAsync(Ct);
            inputs += InputTag().Count(html);
            if (HasPasswordInput(html))
            {
                offenders.Add(url);
            }
        }

        Assert.Contains(urls, u => u.Contains("/signin", StringComparison.Ordinal));
        Assert.True(urls.Count >= 10, "The crawl found too few pages to mean anything.");
        Assert.True(inputs > 0, "The crawl saw no input element, so the check proves nothing.");
        Assert.True(offenders.Count == 0, "Password input on: " + string.Join(", ", offenders));
    }

    [Theory]
    [InlineData("<input type=\"password\" name=\"x\">")]
    [InlineData("<INPUT TYPE=password>")]
    [InlineData("<input type='Password'>")]
    [InlineData("<input name=\"Password\" type=\"text\">")]
    [InlineData("<input id=\"user_pwd\">")]
    [InlineData("<input autocomplete=\"current-password\">")]
    [InlineData("<input\n  name=\"passphrase\">")]
    public void PasswordInputDetector_FlagsPasswordFields(string html)
        => Assert.True(HasPasswordInput(html));

    [Theory]
    [InlineData("<input type=\"email\" name=\"Email\" autocomplete=\"email\">")]
    [InlineData("<input type=\"hidden\" name=\"Next\" value=\"/es/\">")]
    [InlineData("<p>Forgot your password? There is none.</p>")]
    [InlineData("<input name=\"__RequestVerificationToken\" type=\"hidden\" value=\"CfDJ8xPwDq\">")]
    [InlineData("<input name=\"__RequestVerificationToken\" type=\"hidden\" value=\"CfDJ8passwordXpassphrase\">")]
    [InlineData("")]
    public void PasswordInputDetector_IgnoresOtherMarkup(string html)
        => Assert.False(HasPasswordInput(html));

    [Fact]
    public void TheDataModel_HasNoPasswordLikeEntityTableOrColumn()
    {
        var options = new DbContextOptionsBuilder<AppDbContext>().UseNpgsql("Host=localhost;Database=model_only").Options;
        using var db = new AppDbContext(options);
        var names = new List<string>();
        foreach (var entity in db.Model.GetEntityTypes())
        {
            names.Add(entity.ClrType.Name);
            names.Add(entity.GetTableName() ?? string.Empty);
            foreach (var property in entity.GetProperties())
            {
                names.Add(property.Name);
                names.Add(property.GetColumnName());
            }
        }

        Assert.Contains("Session", names);
        Assert.Contains("SignInLink", names);
        Assert.Contains("token_hash", names);
        Assert.True(names.Count > 40, "The model walk saw too few names to mean anything.");
        var offenders = names.Where(IsPasswordLikeName).Distinct(StringComparer.Ordinal).ToList();
        Assert.True(offenders.Count == 0, "Password-like names: " + string.Join(", ", offenders));
    }

    [Theory]
    [InlineData("PasswordHash", true)]
    [InlineData("password_hash", true)]
    [InlineData("user_passwd", true)]
    [InlineData("Pwd", true)]
    [InlineData("PassPhrase", true)]
    [InlineData("TokenHash", false)]
    [InlineData("passenger_count", false)]
    [InlineData("pseudonym", false)]
    [InlineData("", false)]
    public void NameDetector_FlagsOnlyPasswordLikeNames(string name, bool expected)
        => Assert.Equal(expected, IsPasswordLikeName(name));

    private static bool IsPasswordLikeName(string name)
        => Regex.IsMatch(name, PasswordNamePattern, RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2));

    private static bool HasPasswordInput(string html)
        => InputTag().Matches(html).Any(m =>
            Regex.IsMatch(m.Value, "type\\s*=\\s*[\"']?password", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2))
            || NameIdAutocompleteAttribute().Matches(m.Value).Any(a => IsPasswordLikeName(a.Groups["v"].Value)));

    [GeneratedRegex("(?<![\\w-])(?:name|id|autocomplete)\\s*=\\s*(?:\"(?<v>[^\"]*)\"|'(?<v>[^']*)'|(?<v>[^\\s\"'>]+))", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex NameIdAutocompleteAttribute();

    [GeneratedRegex(@"<input\b[^>]*>", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex InputTag();
}
