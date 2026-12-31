using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Microsoft.AspNetCore.Routing.Patterns;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.Web.Web;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// Builds one URL per GET route and language from the running app's endpoint table, so new routes are covered automatically.
public static class RouteCrawler
{
    private static readonly string[] Documents = ["privacy_notice", "cookie_notice", "terms", "community_rules"];

    public static List<string> BuildGetUrls(
        IServiceProvider services, List<string> problems, IReadOnlyDictionary<string, IReadOnlyList<string>>? overrides = null)
    {
        ArgumentNullException.ThrowIfNull(services);
        ArgumentNullException.ThrowIfNull(problems);
        var endpoints = services.GetRequiredService<EndpointDataSource>().Endpoints.OfType<RouteEndpoint>();
        var urls = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var endpoint in endpoints)
        {
            var methods = endpoint.Metadata.GetMetadata<HttpMethodMetadata>();
            if (methods is not null && !methods.HttpMethods.Contains(HttpMethods.Get, StringComparer.OrdinalIgnoreCase))
            {
                continue;
            }

            urls.UnionWith(Expand(endpoint.RoutePattern, problems, overrides));
        }

        return [.. urls];
    }

    public static IEnumerable<string> ExpandPattern(RoutePattern pattern, List<string> problems) => Expand(pattern, problems, null);

    private static IEnumerable<string> Expand(
        RoutePattern pattern, List<string> problems, IReadOnlyDictionary<string, IReadOnlyList<string>>? overrides)
    {
        var paths = new List<string> { string.Empty };
        foreach (var segment in pattern.PathSegments)
        {
            var variants = new List<string> { string.Empty };
            var dropped = false;
            foreach (var part in segment.Parts)
            {
                switch (part)
                {
                    case RoutePatternLiteralPart literal:
                        variants = [.. variants.Select(v => v + literal.Content)];
                        break;
                    case RoutePatternParameterPart parameter:
                        var values = overrides is not null && overrides.TryGetValue(parameter.Name, out var custom) ? [.. custom] : ValuesFor(parameter.Name);
                        if (values.Count == 0 && !parameter.IsOptional)
                        {
                            problems.Add($"{pattern.RawText}: no sample value for required parameter '{parameter.Name}'. Add it to ValuesFor.");
                            return [];
                        }

                        var next = variants.SelectMany(v => values.Select(value => v + value)).ToList();
                        if (parameter.IsOptional)
                        {
                            next.AddRange(variants);
                            dropped = segment.Parts.Count == 1;
                        }

                        variants = next;
                        break;
                    default:
                        problems.Add($"{pattern.RawText}: unsupported route part {part.GetType().Name}.");
                        return [];
                }
            }

            paths = [.. paths.SelectMany(p => variants.Select(v => dropped && v.Length == 0 ? p : p + "/" + v))];
        }

        return paths.Select(p => p.Length == 0 ? "/" : p).Distinct(StringComparer.Ordinal);
    }

    private static List<string> ValuesFor(string parameter) => parameter switch
    {
        SupportedLanguages.RouteKey => [.. SupportedLanguages.All],
        "document" => [.. Documents],
        "version" => ["draft"],
        "token" => ["sample"],
        "id" => ["1"],
        "cityId" => ["0"],
        "listingId" => ["0"],
        "pseudonym" => ["sample-pseudonym"],
        _ => [],
    };
}
