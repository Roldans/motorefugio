using System.Security.Cryptography;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// Synthetic data only: every address ends in the reserved .invalid domain.
public static class Synthetic
{
    public const string EmailDomain = "@example.invalid";

    public static string Email() => "rider-" + Hex(8) + EmailDomain;

    // Letters only, so it always passes the pseudonym rules (fewer than 7 digits).
    public static string Pseudonym()
        => "Rider-" + string.Concat(RandomNumberGenerator.GetBytes(8).Select(b => (char)('a' + (b % 26))));

    private static string Hex(int bytes) => Convert.ToHexString(RandomNumberGenerator.GetBytes(bytes)).ToLowerInvariant();
}

public sealed class AccountBuilder(TimeProvider time)
{
    private readonly Account _account = new()
    {
        Email = Synthetic.Email(),
        Pseudonym = Synthetic.Pseudonym(),
        Languages = ["es"],
        InterfaceLanguage = "es",
        LastActivityOn = time.TodayInMadrid(),
    };

    public AccountBuilder WithEmail(string email)
    {
        RequireSyntheticEmail(email);
        _account.Email = email;
        return this;
    }

    public AccountBuilder WithPseudonym(string pseudonym)
    {
        _account.Pseudonym = pseudonym;
        return this;
    }

    public AccountBuilder WithLanguages(params string[] languages)
    {
        _account.Languages = languages;
        return this;
    }

    public AccountBuilder WithInterfaceLanguage(string language)
    {
        _account.InterfaceLanguage = language;
        return this;
    }

    public AccountBuilder AsTraveller()
    {
        _account.IsTraveller = true;
        return this;
    }

    public AccountBuilder AsModerator()
    {
        _account.IsModerator = true;
        return this;
    }

    public AccountBuilder WithLastActivityOn(DateOnly date)
    {
        _account.LastActivityOn = date;
        return this;
    }

    public Account Build()
    {
        RequireSyntheticEmail(_account.Email);
        return _account;
    }

    public async Task<Account> InsertAsync(AppDbContext context, CancellationToken ct)
    {
        var account = Build();
        context.Add(account);
        await context.SaveChangesAsync(ct);
        return account;
    }

    private static void RequireSyntheticEmail(string email)
    {
        if (!email.EndsWith(Synthetic.EmailDomain, StringComparison.OrdinalIgnoreCase))
        {
            throw new ArgumentException("Test emails must end with " + Synthetic.EmailDomain + ".", nameof(email));
        }
    }
}
