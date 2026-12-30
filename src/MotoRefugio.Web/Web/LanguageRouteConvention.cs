using System.Collections.Frozen;
using System.Globalization;
using Microsoft.AspNetCore.Routing;
using Microsoft.AspNetCore.Mvc.ApplicationModels;
using Microsoft.Net.Http.Headers;

namespace MotoRefugio.Web.Web;

public static class SupportedLanguages
{
    public const string Default = "es";

    public const string RouteKey = "lang";

    public static readonly IReadOnlyList<string> All = ["es", "it", "en"];

    public const string ConstraintName = "supportedlang";

    public const string RouteConstraint = "{" + RouteKey + ":" + ConstraintName + "}";

    private static readonly FrozenSet<string> AllSet = All.ToFrozenSet(StringComparer.Ordinal);

    public static bool IsSupported(string? value) => value is not null && AllSet.Contains(value);

    // Picks the best supported language for an Accept-Language header value. Never throws.
    public static string Pick(string? acceptLanguage)
    {
        if (string.IsNullOrWhiteSpace(acceptLanguage))
        {
            return Default;
        }

        if (!StringWithQualityHeaderValue.TryParseList([acceptLanguage], out var parsed))
        {
            return Default;
        }

        var candidates = parsed
            .Where(p => p.Value.HasValue && (p.Quality ?? 1.0) > 0)
            .OrderByDescending(p => p.Quality ?? 1.0);

        foreach (var candidate in candidates)
        {
            var tag = candidate.Value.Value!;
            var dash = tag.IndexOf('-', StringComparison.Ordinal);
            var primary = (dash < 0 ? tag : tag[..dash]).ToLowerInvariant();
            if (AllSet.Contains(primary))
            {
                return primary;
            }
        }

        return Default;
    }
}

// Case-sensitive match against the supported languages (the built-in regex constraint ignores case).
public sealed class SupportedLanguageConstraint : IRouteConstraint
{
    public bool Match(HttpContext? httpContext, IRouter? route, string routeKey, RouteValueDictionary values, RouteDirection routeDirection)
        => values.TryGetValue(routeKey, out var value) && SupportedLanguages.IsSupported(Convert.ToString(value, CultureInfo.InvariantCulture));
}

// Puts the language segment in front of every page route and keeps a single URL for the home page.
public sealed class LanguageRouteConvention : IPageRouteModelConvention
{
    // Pages here keep the route they declare; they choose the language themselves (the sign-in link page /s/{token}, the unsubscribe page /u/{token}).
    private static readonly string[] UnprefixedFolders = ["/Pages/S/", "/Pages/U/"];

    public void Apply(PageRouteModel model)
    {
        if (UnprefixedFolders.Any(f => model.RelativePath.StartsWith(f, StringComparison.Ordinal)))
        {
            return;
        }

        var hasEmptySelector = model.Selectors.Any(s => s.AttributeRouteModel?.Template?.Length == 0);
        foreach (var selector in model.Selectors.ToList())
        {
            var route = selector.AttributeRouteModel;
            if (route is null)
            {
                continue;
            }

            var template = (route.Template ?? string.Empty).TrimStart('/');
            if (hasEmptySelector && template == "Index")
            {
                model.Selectors.Remove(selector);
                continue;
            }

            route.Template = template.Length == 0
                ? SupportedLanguages.RouteConstraint
                : SupportedLanguages.RouteConstraint + "/" + template;
        }
    }
}
