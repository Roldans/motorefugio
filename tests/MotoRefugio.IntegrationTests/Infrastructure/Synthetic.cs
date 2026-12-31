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

    // A reserved fictional UK mobile range plus random digits, so the value is unique per run and never a real number.
    public static string Phone() => "+44 7700 900" + Digits(3);

    public static string StreetAddress()
        => "Calle Sintetica-" + Hex(3) + " " + (RandomNumberGenerator.GetInt32(1, 200)).ToString(System.Globalization.CultureInfo.InvariantCulture) + ", " + Digits(5);

    private static string Digits(int count)
        => string.Concat(Enumerable.Range(0, count).Select(_ => (char)('0' + RandomNumberGenerator.GetInt32(10))));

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

    public AccountBuilder WithBike(string bike)
    {
        _account.Bike = bike;
        return this;
    }

    public AccountBuilder AsTraveller()
    {
        _account.IsTraveller = true;
        return this;
    }

    public AccountBuilder AsTraveller(string bike)
    {
        _account.IsTraveller = true;
        _account.Bike = bike;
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
