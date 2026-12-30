using Microsoft.AspNetCore.Authentication.Cookies;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.Extensions.Options;
using Microsoft.Extensions.Primitives;

namespace MotoRefugio.Web.Auth;

/// <summary>
/// Keeps a sign-in from reusing the session key a browser already holds (CWE-384). On the sign-in link page the
/// incoming session cookie is hidden from the authentication handler, so a success stores a brand-new key; the
/// old key is remembered here and deleted by <see cref="SessionService"/> only when the sign-in succeeds.
/// </summary>
public sealed class FreshSignInMiddleware(RequestDelegate next, IOptionsMonitor<CookieAuthenticationOptions> options)
{
    public const string StaleKeyItem = "MotoRefugio.Auth.StaleSessionKey";

    private const string SessionIdClaim = "Microsoft.AspNetCore.Authentication.Cookies-SessionId";
    private const string SignInPage = "/Pages/S/Token.cshtml";

    public Task InvokeAsync(HttpContext context)
    {
        ArgumentNullException.ThrowIfNull(context);
        var page = context.GetEndpoint()?.Metadata.GetMetadata<PageActionDescriptor>();
        if (page is not null && string.Equals(page.RelativePath, SignInPage, StringComparison.Ordinal))
        {
            HideSessionCookie(context);
        }

        return next(context);
    }

    private void HideSessionCookie(HttpContext context)
    {
        var cookieOptions = options.Get(AuthRegistration.Scheme);
        var value = cookieOptions.CookieManager.GetRequestCookie(context, AuthRegistration.CookieName);
        if (string.IsNullOrEmpty(value))
        {
            return;
        }

        var key = cookieOptions.TicketDataFormat.Unprotect(value)?.Principal.FindFirst(SessionIdClaim)?.Value;
        if (!string.IsNullOrEmpty(key))
        {
            context.Items[StaleKeyItem] = key;
        }

        var prefix = AuthRegistration.CookieName;
        var kept = context.Request.Cookies
            .Where(c => !c.Key.StartsWith(prefix, StringComparison.Ordinal))
            .Select(c => new KeyValuePair<string, string>(c.Key, c.Value))
            .ToList();
        context.Request.Headers.Cookie = new StringValues(
            kept.Select(c => c.Key + "=" + c.Value).ToArray());
    }
}
