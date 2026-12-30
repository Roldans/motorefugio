using Microsoft.AspNetCore.Http;

namespace MotoRefugio.Web.Web;

// Global response rules from contracts/http-routes.md. Headers are overwritten, never appended.
public sealed class SecurityHeadersMiddleware(RequestDelegate next)
{
    public const string ContentSecurityPolicy =
        "default-src 'self'; img-src 'self' data: blob:; worker-src 'self' blob:; style-src 'self'; "
        + "script-src 'self'; frame-ancestors 'none'; form-action 'self'";

    public const string ReferrerPolicy = "same-origin";

    public const string ContentTypeOptions = "nosniff";

    public Task InvokeAsync(HttpContext context)
    {
        context.Response.OnStarting(static state =>
        {
            var headers = ((HttpContext)state).Response.Headers;
            headers["Content-Security-Policy"] = ContentSecurityPolicy;
            headers["Referrer-Policy"] = ReferrerPolicy;
            headers["X-Content-Type-Options"] = ContentTypeOptions;
            return Task.CompletedTask;
        }, context);
        return next(context);
    }
}

public static class SecurityHeadersExtensions
{
    public const string AntiforgeryCookieName = "mr_af";

    public static IApplicationBuilder UseSecurityHeaders(this IApplicationBuilder app)
        => app.UseMiddleware<SecurityHeadersMiddleware>();

    // Session cookie: no Expiration and no MaxAge.
    public static IServiceCollection AddAppAntiforgery(this IServiceCollection services)
        => services.AddAntiforgery(options =>
        {
            options.Cookie.Name = AntiforgeryCookieName;
            options.Cookie.HttpOnly = true;
            options.Cookie.SecurePolicy = CookieSecurePolicy.Always;
            options.Cookie.SameSite = SameSiteMode.Strict;
        });
}
