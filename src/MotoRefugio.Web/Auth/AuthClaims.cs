using System.Globalization;
using System.Security.Claims;

namespace MotoRefugio.Web.Auth;

/// <summary>Claim types carried by the session ticket. The ticket never holds an email or a pseudonym.</summary>
public static class AuthClaims
{
    public const string Id = "Id";

    public const string PublicId = "PublicId";

    public const string SignInKind = "SignInKind";

    public const string Moderator = "Moderator";

    public static long? GetAccountId(ClaimsPrincipal? principal)
        => long.TryParse(
            principal?.FindFirst(Id)?.Value, NumberStyles.None, CultureInfo.InvariantCulture, out var id) ? id : null;

    public static Guid? GetPublicId(ClaimsPrincipal? principal)
        => Guid.TryParse(principal?.FindFirst(PublicId)?.Value, out var id) ? id : null;

    public static string? GetSignInKind(ClaimsPrincipal? principal) => principal?.FindFirst(SignInKind)?.Value;

    public static bool IsModerator(ClaimsPrincipal? principal)
        => principal?.HasClaim(Moderator, "true") == true;
}
