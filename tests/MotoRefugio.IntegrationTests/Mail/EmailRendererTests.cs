using System.Security.Cryptography;
using Microsoft.AspNetCore.Mvc.Razor;
using Microsoft.AspNetCore.Mvc.ViewFeatures;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using Microsoft.Extensions.Time.Testing;
using MimeKit;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Mail;

// Razor view discovery needs the real host, so these run against the web application factory (no database needed).
public class EmailRendererTests : IClassFixture<WebApplicationFactory<Program>>
{
    private const string BaseUrl = "http://localhost:5000";
    private const string Contact = "contact@example.invalid";
    private static readonly string AccountSegment = Guid.NewGuid().ToString("N");
    private static readonly string UnsubscribeSegment = Guid.NewGuid().ToString("N");
    private static readonly string AccountUrl = "http://localhost:5000/s/" + AccountSegment;
    private static readonly string UnsubscribeUrl = "http://localhost:5000/u/" + UnsubscribeSegment;

    private readonly WebApplicationFactory<Program> _factory;

    public EmailRendererTests(WebApplicationFactory<Program> factory) => _factory = factory.WithWebHostBuilder(b => b.UseSetting("Jobs:Enabled", "false"));

    private EmailRenderer Renderer() => new(
        _factory.Services.GetRequiredService<IRazorViewEngine>(),
        _factory.Services.GetRequiredService<ITempDataProvider>(),
        _factory.Services.GetRequiredService<IServiceScopeFactory>(),
        Options.Create(new EmailOptions { PublicBaseUrl = BaseUrl, ContactAddress = Contact }),
        new FakeTimeProvider(new DateTimeOffset(2027, 1, 15, 10, 0, 0, TimeSpan.Zero)));

    private static Account Recipient(string language = "es", bool optOut = false) => new()
    {
        Email = "rider-" + Convert.ToHexString(RandomNumberGenerator.GetBytes(4)).ToLowerInvariant() + "@example.invalid",
        Pseudonym = "Rider-test",
        InterfaceLanguage = language,
        NotificationsOptOut = optOut,
    };

    private static EmailRequest Request(
        EmailKind kind = EmailKind.Transactional,
        Account? recipient = null,
        string? language = null,
        bool includeAccountLink = true)
        => new(
            "preview",
            kind,
            recipient?.Email ?? "someone@example.invalid",
            "Subject",
            recipient,
            language,
            includeAccountLink,
            AccountUrl,
            UnsubscribeUrl);

    private async Task<MimeMessage> RenderAsync(EmailRequest request)
        => Assert.IsType<MimeMessage>(await Renderer().RenderAsync(request, TestContext.Current.CancellationToken));

    [Fact]
    public async Task Render_ShowsTheReasonHtmlEncoded()
    {
        var request = new EmailRequest(
            "E05_listing_rejected", EmailKind.Transactional, "host@example.invalid", "Subject", Recipient("en"), AccountUrl: AccountUrl,
            Reason: "Too <b>vague</b> & short");

        var message = await RenderAsync(request);

        Assert.Contains("Too &lt;b&gt;vague&lt;/b&gt; &amp; short", message.HtmlBody, StringComparison.Ordinal);
        Assert.DoesNotContain("<b>vague</b>", message.HtmlBody, StringComparison.Ordinal);
        Assert.Contains("Too <b>vague</b> & short", message.TextBody, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Render_UsesTheRecipientLanguage()
    {
        var es = (await RenderAsync(Request(recipient: Recipient("es")))).HtmlBody;
        var it = (await RenderAsync(Request(recipient: Recipient("it")))).HtmlBody;
        var en = (await RenderAsync(Request(recipient: Recipient("en")))).HtmlBody;

        Assert.Contains("Aviso de privacidad", es, StringComparison.Ordinal);
        Assert.Contains("Informativa sulla privacy", it, StringComparison.Ordinal);
        Assert.Contains("Privacy notice", en, StringComparison.Ordinal);
        Assert.Equal(3, new[] { es, it, en }.Distinct().Count());
    }

    [Fact]
    public async Task Render_UnsupportedLanguageFallsBackToSpanish()
    {
        var body = (await RenderAsync(Request(recipient: Recipient("fr")))).HtmlBody;

        Assert.Contains("Aviso de privacidad", body, StringComparison.Ordinal);
        Assert.Contains($"{BaseUrl}/es/legal/privacy_notice/", body, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Render_RecipientWithoutAccountUsesTheRequestLanguage()
    {
        var body = (await RenderAsync(Request(language: "en"))).HtmlBody;

        Assert.Contains("Privacy notice", body, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("es")]
    [InlineData("it")]
    [InlineData("en")]
    public async Task Render_FooterAlwaysHasPrivacyUrlAndContact(string language)
    {
        var message = await RenderAsync(Request(EmailKind.Notification, Recipient(language)));

        foreach (var body in new[] { message.HtmlBody, message.TextBody })
        {
            Assert.Contains($"{BaseUrl}/{language}/legal/privacy_notice/", body, StringComparison.Ordinal);
            Assert.Contains(Contact, body, StringComparison.Ordinal);
        }
    }

    [Fact]
    public async Task Render_AccountLinkPresentForAnAccountHolder()
    {
        var message = await RenderAsync(Request(recipient: Recipient()));

        Assert.Contains(AccountUrl, message.HtmlBody, StringComparison.Ordinal);
        Assert.Contains(AccountUrl, message.TextBody, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Render_AccountLinkAbsentWhenExcluded()
    {
        var message = await RenderAsync(Request(recipient: Recipient(), includeAccountLink: false));

        Assert.DoesNotContain(AccountUrl, message.HtmlBody, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Render_AccountLinkAbsentWithoutAnAccount()
    {
        var message = await RenderAsync(Request(recipient: null));

        Assert.DoesNotContain(AccountUrl, message.HtmlBody, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Render_UnsubscribeOnlyOnNotifications()
    {
        var notification = await RenderAsync(Request(EmailKind.Notification, Recipient()));
        var transactional = await RenderAsync(Request(EmailKind.Transactional, Recipient()));

        Assert.Contains(UnsubscribeUrl, notification.HtmlBody, StringComparison.Ordinal);
        Assert.Equal($"<{UnsubscribeUrl}>", notification.Headers["List-Unsubscribe"]);
        Assert.Equal("List-Unsubscribe=One-Click", notification.Headers["List-Unsubscribe-Post"]);
        Assert.DoesNotContain(UnsubscribeUrl, transactional.HtmlBody, StringComparison.Ordinal);
        Assert.Null(transactional.Headers["List-Unsubscribe"]);
        Assert.Null(transactional.Headers["List-Unsubscribe-Post"]);
    }

    [Fact]
    public async Task Render_OptedOutNotificationIsSuppressed()
    {
        var result = await Renderer().RenderAsync(
            Request(EmailKind.Notification, Recipient(optOut: true)), TestContext.Current.CancellationToken);

        Assert.Null(result);
    }

    [Fact]
    public async Task Render_OptedOutTransactionalIsStillRendered()
    {
        var message = await RenderAsync(Request(EmailKind.Transactional, Recipient(optOut: true)));

        Assert.NotNull(message);
    }

    [Fact]
    public async Task Render_NotificationRenderedWhenNotOptedOutOrWithoutAccount()
    {
        Assert.NotNull(await RenderAsync(Request(EmailKind.Notification, Recipient(optOut: false))));
        Assert.NotNull(await RenderAsync(Request(EmailKind.Notification, recipient: null)));
    }

    [Fact]
    public async Task Render_NotificationWithoutUnsubscribeUrlThrows()
    {
        var request = Request(EmailKind.Notification, Recipient()) with { UnsubscribeUrl = null };

        await Assert.ThrowsAsync<ArgumentException>(
            () => Renderer().RenderAsync(request, TestContext.Current.CancellationToken));
    }

    [Theory]
    [InlineData("../secret")]
    [InlineData("pre view")]
    [InlineData("a/b")]
    public async Task Render_BadTemplateIdThrows(string id)
    {
        var request = Request(recipient: Recipient()) with { TemplateId = id };

        await Assert.ThrowsAsync<ArgumentException>(
            () => Renderer().RenderAsync(request, TestContext.Current.CancellationToken));
    }

    [Fact]
    public async Task Render_UnknownTemplateThrows()
    {
        var request = Request(recipient: Recipient()) with { TemplateId = "missing" };

        await Assert.ThrowsAsync<InvalidOperationException>(
            () => Renderer().RenderAsync(request, TestContext.Current.CancellationToken));
    }

    [Fact]
    public async Task Render_HasCommonHeadersAndNoRemoteContent()
    {
        var message = await RenderAsync(Request(EmailKind.Notification, Recipient("en")));

        Assert.Equal("auto-generated", message.Headers["Auto-Submitted"]);
        Assert.False(string.IsNullOrEmpty(message.MessageId));
        Assert.DoesNotContain("<img", message.HtmlBody, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("src=", message.HtmlBody, StringComparison.OrdinalIgnoreCase);
        Assert.NotNull(message.TextBody);
        Assert.DoesNotContain('<', message.TextBody);
    }

    [Fact]
    public async Task Render_SubjectWithLineBreakIsRejected()
    {
        var request = Request(recipient: Recipient("en")) with { Subject = "Hi\r\nBcc: someone@example.invalid" };

        await Assert.ThrowsAsync<ArgumentException>(
            () => Renderer().RenderAsync(request, TestContext.Current.CancellationToken));
    }

    [Theory]
    [InlineData("/u/relative")]
    [InlineData("javascript:alert(1)")]
    [InlineData("http://localhost:5000/u/x\r\nBcc: someone@example.invalid")]
    public async Task Render_BadUnsubscribeUrlIsRejected(string url)
    {
        var request = Request(EmailKind.Notification, Recipient("en")) with { UnsubscribeUrl = url };

        await Assert.ThrowsAsync<ArgumentException>(
            () => Renderer().RenderAsync(request, TestContext.Current.CancellationToken));
    }

    [Fact]
    public async Task Render_BadAccountUrlIsRejected()
    {
        var request = Request(recipient: Recipient("en")) with { AccountUrl = "javascript:alert(1)" };

        await Assert.ThrowsAsync<ArgumentException>(
            () => Renderer().RenderAsync(request, TestContext.Current.CancellationToken));
    }

    [Fact]
    public async Task Render_ValidHttpsUnsubscribeUrlStillWorks()
    {
        var request = Request(EmailKind.Notification, Recipient("en")) with { UnsubscribeUrl = "https://example.com/u/" + UnsubscribeSegment };

        var message = await RenderAsync(request);

        Assert.Equal("<https://example.com/u/" + UnsubscribeSegment + ">", message.Headers["List-Unsubscribe"]);
    }

    [Fact]
    public async Task Render_MessageIdUsesTheFromDomain()
    {
        var message = await RenderAsync(Request(recipient: Recipient("en")));

        Assert.EndsWith("@example.invalid", message.MessageId, StringComparison.Ordinal);
        Assert.DoesNotContain(Environment.MachineName, message.MessageId, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public async Task Render_MissingSettingsThrowByKeyName()
    {
        var renderer = new EmailRenderer(
            _factory.Services.GetRequiredService<IRazorViewEngine>(),
            _factory.Services.GetRequiredService<ITempDataProvider>(),
            _factory.Services.GetRequiredService<IServiceScopeFactory>(),
            Options.Create(new EmailOptions()),
            TimeProvider.System);

        var ex = await Assert.ThrowsAsync<InvalidOperationException>(
            () => renderer.RenderAsync(Request(), TestContext.Current.CancellationToken));
        Assert.Contains("Email:PublicBaseUrl", ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Host_RegistersTheRenderer()
    {
        Assert.NotNull(_factory.Services.GetRequiredService<EmailRenderer>());
    }
}
