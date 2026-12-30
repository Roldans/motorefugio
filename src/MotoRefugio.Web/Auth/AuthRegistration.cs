using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Authentication.Cookies;
using Microsoft.Extensions.Options;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Auth;

public static class AuthRegistration
{
    public const string Scheme = "mr_session";

    public const string CookieName = "mr_session";

    public static IServiceCollection AddAppAuthentication(this IServiceCollection services)
    {
        services.AddAuthentication(Scheme).AddCookie(Scheme, options =>
        {
            options.Cookie.Name = CookieName;
            options.Cookie.HttpOnly = true;
            options.Cookie.SecurePolicy = CookieSecurePolicy.Always;
            options.Cookie.SameSite = SameSiteMode.Lax;
            options.Cookie.MaxAge = SessionService.Lifetime;
            options.ExpireTimeSpan = SessionService.Lifetime;
            options.SlidingExpiration = false;
            options.Events.OnRedirectToLogin = context => RedirectToSignIn(context.HttpContext, context.Response);
            options.Events.OnRedirectToAccessDenied = context => RedirectToSignIn(context.HttpContext, context.Response);
        });
        services.AddAuthorization();
        services.AddSingleton<DbTicketStore>();
        services.AddSingleton<ITicketStore>(sp => sp.GetRequiredService<DbTicketStore>());
        services.AddSingleton<IPostConfigureOptions<CookieAuthenticationOptions>, SessionStorePostConfigure>();
        services.AddScoped<SessionService>();
        return services;
    }

    private static Task RedirectToSignIn(HttpContext context, HttpResponse response)
    {
        var language = context.GetRouteValue(SupportedLanguages.RouteKey) as string;
        if (!SupportedLanguages.IsSupported(language))
        {
            language = SupportedLanguages.Pick(context.Request.Headers.AcceptLanguage.ToString());
        }

        var url = $"/{language}/signin/";
        var next = context.Request.Path + context.Request.QueryString;
        if (HttpMethods.IsGet(context.Request.Method) && TargetPaths.IsValidShape(next))
        {
            url += "?next=" + Uri.EscapeDataString(next);
        }

        response.Redirect(url);
        return Task.CompletedTask;
    }

    private sealed class SessionStorePostConfigure(DbTicketStore store, TimeProvider time)
        : IPostConfigureOptions<CookieAuthenticationOptions>
    {
        public void PostConfigure(string? name, CookieAuthenticationOptions options)
        {
            if (name != Scheme)
            {
                return;
            }

            options.SessionStore = store;
            options.TimeProvider = time;
        }
    }
}
