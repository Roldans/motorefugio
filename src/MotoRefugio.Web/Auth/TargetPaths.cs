using Microsoft.AspNetCore.Routing;
using Microsoft.AspNetCore.Routing.Template;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Auth;

/// <summary>Validation of the internal path a sign-in link leads to. Never an external URL.</summary>
public static class TargetPaths
{
    public const int MaxLength = 200;

    public static string Home(string language) => $"/{Normalise(language)}/";

    public static string Signup(string language) => $"/{Normalise(language)}/signup/";

    /// <summary>
    /// Pure shape check: one leading slash, a supported language first, ASCII only, no control characters,
    /// no backslash, no "//", no "." or ".." segment, no "%" in the path, no fragment, at most 200 characters.
    /// </summary>
    public static bool IsValidShape(string? path) => Language(path) is not null;

    /// <summary>The language segment of a path that has a valid shape, otherwise null.</summary>
    public static string? Language(string? path)
    {
        if (string.IsNullOrEmpty(path) || path.Length > MaxLength || path[0] != '/')
        {
            return null;
        }

        foreach (var c in path)
        {
            if (c is < ' ' or > '~' or '\\' or '#')
            {
                return null;
            }
        }

        if (path.Contains("//", StringComparison.Ordinal))
        {
            return null;
        }

        var query = path.IndexOf('?', StringComparison.Ordinal);
        var pathOnly = query < 0 ? path : path[..query];
        if (pathOnly.Contains('%', StringComparison.Ordinal))
        {
            return null;
        }

        var segments = pathOnly.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (segments.Length == 0 || segments.Any(s => s is "." or ".."))
        {
            return null;
        }

        return SupportedLanguages.IsSupported(segments[0]) ? segments[0] : null;
    }

    /// <summary>Valid shape and the path part matches a GET route.</summary>
    public static bool IsValid(string? path, Func<string, bool> routeMatches)
    {
        ArgumentNullException.ThrowIfNull(routeMatches);
        return IsValidShape(path) && routeMatches(PathPart(path!));
    }

    /// <summary>The path when it is valid, otherwise the home page in the given language.</summary>
    public static string Resolve(string? path, string language, Func<string, bool> routeMatches)
        => IsValid(path, routeMatches) ? path! : Home(language);

    public static string PathPart(string path)
    {
        var query = path.IndexOf('?', StringComparison.Ordinal);
        return query < 0 ? path : path[..query];
    }

    private static string Normalise(string language)
        => SupportedLanguages.IsSupported(language) ? language : SupportedLanguages.Default;
}

/// <summary>The GET routes of the running app, used to check that a target path leads somewhere.</summary>
public sealed class TargetRouteTable(EndpointDataSource endpoints)
{
    private readonly Lazy<IReadOnlyList<TemplateMatcher>> _matchers = new(() => Build(endpoints));

    public bool Matches(string pathOnly)
    {
        var path = pathOnly.Length > 1 ? pathOnly.TrimEnd('/') : pathOnly;
        var values = new RouteValueDictionary();
        foreach (var matcher in _matchers.Value)
        {
            values.Clear();
            if (matcher.TryMatch(new PathString(path), values))
            {
                return true;
            }
        }

        return false;
    }

    private static List<TemplateMatcher> Build(EndpointDataSource source)
    {
        var result = new List<TemplateMatcher>();
        foreach (var endpoint in source.Endpoints.OfType<RouteEndpoint>())
        {
            var methods = endpoint.Metadata.GetMetadata<IHttpMethodMetadata>();
            if (methods is not null && !methods.HttpMethods.Contains("GET", StringComparer.OrdinalIgnoreCase))
            {
                continue;
            }

            var raw = endpoint.RoutePattern.RawText;
            if (string.IsNullOrEmpty(raw))
            {
                continue;
            }

            result.Add(new TemplateMatcher(
                TemplateParser.Parse(raw), new RouteValueDictionary(endpoint.RoutePattern.Defaults)));
        }

        return result;
    }
}
