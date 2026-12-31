using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Localization;
using Microsoft.Extensions.Options;
using MimeKit;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Pages.SignIn;

[EnableRateLimiting(RateLimitPolicies.SignIn)]
public sealed class IndexModel(
    AppDbContext db,
    SignInLinkService links,
    AbuseLog abuse,
    EmailRenderer renderer,
    IEmailSender sender,
    IStringLocalizer<SharedResource> localizer,
    IOptions<EmailOptions> emailOptions,
    IOptions<RateLimitingOptions> limits,
    TimeProvider time,
    ILogger<IndexModel> logger) : PageModel
{
    private const int MaxEmailLength = 254;

    [BindProperty]
    public string? Email { get; set; }

    [BindProperty(SupportsGet = true)]
    public string? Next { get; set; }

    [BindProperty(SupportsGet = true)]
    public string? Reason { get; set; }

    public bool NeedsMagicLink => string.Equals(Reason, "moderator", StringComparison.Ordinal);

    public bool Sent { get; private set; }

    public bool InvalidEmail { get; private set; }

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public void OnGet()
    {
    }

    public async Task<IActionResult> OnPostAsync(CancellationToken ct)
    {
        var email = Normalise(Email);
        if (email is null)
        {
            InvalidEmail = true;
            return Page();
        }

        var language = Language;
        var ip = HttpContext.Connection.RemoteIpAddress?.ToString() ?? "unknown";
        var window = TimeSpan.FromMinutes(limits.Value.SignInPerEmailWindowMinutes);
        var recent = await abuse.CountSinceAsync(AbuseKinds.SignInRequest, email, time.GetUtcNow().Subtract(window), ct);
        await abuse.RecordAsync(AbuseKinds.SignInRequest, ip, ct);
        await abuse.RecordAsync(AbuseKinds.SignInRequest, email, ct);

        if (recent < limits.Value.SignInPerEmailPermits)
        {
            await SendLinkAsync(email, language, ct);
        }

        Sent = true;
        Email = null;
        return Page();
    }

    private static string? Normalise(string? raw)
    {
        var email = raw?.Trim().ToLowerInvariant();
        if (string.IsNullOrEmpty(email) || email.Length > MaxEmailLength
            || email.AsSpan().IndexOfAny('\r', '\n', '\0') >= 0
            || !MailboxAddress.TryParse(email, out var parsed)
            || !string.Equals(parsed.Address, email, StringComparison.Ordinal))
        {
            return null;
        }

        return email;
    }

    private async Task SendLinkAsync(string email, string routeLanguage, CancellationToken ct)
    {
        try
        {
            var account = await db.Set<Data.Entities.Account>().AsNoTracking()
                .FirstOrDefaultAsync(a => a.Email.ToLower() == email, ct);
            var token = account is null
                ? await links.CreateMagicForNewEmailAsync(email, routeLanguage, ct)
                : await links.CreateMagicAsync(account, Next, account.InterfaceLanguage, ct);
            var emailLanguage = account is not null && SupportedLanguages.IsSupported(account.InterfaceLanguage)
                ? account.InterfaceLanguage
                : routeLanguage;
            var url = SignInLinkService.BuildUrl(emailOptions.Value.PublicBaseUrl ?? string.Empty, token);
            var request = new EmailRequest(
                "E01_magic_link",
                EmailKind.Transactional,
                email,
                Subject(emailLanguage),
                Recipient: account,
                Language: emailLanguage,
                IncludeAccountLink: false,
                ActionUrl: url);
            var message = await renderer.RenderAsync(request, ct);
            if (message is not null)
            {
                await sender.SendAsync(message, new EmailContext("E01_magic_link", account?.Id), ct);
            }
        }
        catch (OperationCanceledException)
        {
            throw;
        }
#pragma warning disable CA1031 // The visitor must see the same page whether or not sending worked.
        catch (Exception ex)
#pragma warning restore CA1031
        {
            logger.LogError("Sending a sign-in email failed ({ExceptionType}).", ex.GetType().Name);
        }
    }

    private string Subject(string language)
    {
        var previous = CultureInfo.CurrentUICulture;
        CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo(language);
        try
        {
            return localizer["EmailMagicLinkSubject"].Value;
        }
        finally
        {
            CultureInfo.CurrentUICulture = previous;
        }
    }
}
