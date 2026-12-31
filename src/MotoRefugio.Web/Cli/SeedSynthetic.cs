using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Cli;

/// <summary>
/// The seed-synthetic CLI verb: loads synthetic data for development and tests. It runs only in Development, refuses everywhere else and only
/// ever uses addresses under <see cref="Domain"/>. It is idempotent: rows that already exist are left alone.
/// </summary>
public static class SeedSynthetic
{
    public const string Domain = "@example.invalid";

    public static string Address(string localPart)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(localPart);
        return RequireSynthetic(localPart + Domain);
    }

    public static string RequireSynthetic(string email)
    {
        ArgumentNullException.ThrowIfNull(email);
        if (!email.EndsWith(Domain, StringComparison.OrdinalIgnoreCase)
            || email.Length == Domain.Length
            || email.IndexOf('@') != email.Length - Domain.Length)
        {
            throw new ArgumentException("Seed data may only use synthetic addresses.", nameof(email));
        }

        return email;
    }

    public static int RunVerb(IConfiguration config, string environmentName, TextWriter stdout, TextWriter stderr)
    {
        ArgumentNullException.ThrowIfNull(config);
        ArgumentNullException.ThrowIfNull(stdout);
        ArgumentNullException.ThrowIfNull(stderr);
        if (!string.Equals(environmentName, Environments.Development, StringComparison.OrdinalIgnoreCase))
        {
            stderr.WriteLine("seed-synthetic runs only in Development; it refuses to run in Production or any other environment.");
            return CommandRunner.Refused;
        }

        var connectionString = config.GetConnectionString("Main");
        if (string.IsNullOrWhiteSpace(connectionString))
        {
            stderr.WriteLine("ConnectionStrings:Main is required.");
            return CommandRunner.ConfigInvalid;
        }

        try
        {
            using var db = new AppDbContext(new DbContextOptionsBuilder<AppDbContext>().UseNpgsql(connectionString).Options);
            var created = Seed(db);
            stdout.WriteLine($"Synthetic seed done ({created.Accounts} accounts, {created.Cities} cities, {created.Listings} listings, {created.Requests} requests, {created.Stays} stays created)");
            return CommandRunner.Ok;
        }
        catch (Exception ex)
        {
            // Only the type: provider messages can echo the connection string.
            stderr.WriteLine("Synthetic seed failed: " + ex.GetType().Name);
            return CommandRunner.DatabaseError;
        }
    }

    private readonly record struct SeedCounts(int Accounts, int Cities, int Listings, int Requests, int Stays);

    private sealed record SeedCity(string RegionCode, string Country, string RegionName, string CityName, decimal Lat, decimal Lon);

    private sealed record SeedHost(string Local, string Pseudonym, string City, string Status, string[] Languages, string HouseRules, string? Reason);

    private static readonly SeedCity[] Cities =
    [
        new("SYN-ES-1", "ES", "Synthetic Region ES One", "Synthetica Alta", 40.4168m, -3.7038m),
        new("SYN-ES-2", "ES", "Synthetic Region ES Two", "Synthetica Baja", 41.3874m, 2.1686m),
        new("SYN-IT-1", "IT", "Synthetic Region IT One", "Sintetica Nord", 45.4642m, 9.1900m),
    ];

    private static readonly SeedHost[] Hosts =
    [
        new("seed-host-pending", "Seed-Pending", "Synthetica Alta", ListingStatuses.Pending, ["es"], "Quiet after ten.", null),
        new("seed-host-approved-es", "Seed-Approved-ES", "Synthetica Alta", ListingStatuses.Approved, ["es", "en"], "Shoes off inside.", null),
        new("seed-host-approved-it", "Seed-Approved-IT", "Sintetica Nord", ListingStatuses.Approved, ["it", "en"], "Helmets stay in the hall.", null),
        new("seed-host-rejected", "Seed-Rejected", "Synthetica Baja", ListingStatuses.Rejected, ["es"], "Open house.", "Please describe the space in more detail."),
        new("seed-host-paused", "Seed-Paused", "Synthetica Baja", ListingStatuses.Paused, ["es", "it"], "No smoking indoors.", null),
    ];

    private sealed record SeedTraveller(string Local, string Pseudonym, string Bike);

    private sealed record SeedRequest(string Traveller, string Host, string State, int ArrivalInDays, int Nights, int People, bool Stay);

    private static readonly SeedTraveller[] Travellers =
    [
        new("seed-traveller-one", "Seed-Traveller-One", "Synthetic Adventurer 800"),
        new("seed-traveller-two", "Seed-Traveller-Two", "Synthetic Tourer 1200"),
    ];

    // Each traveller has at most two pending requests, below the limit of three (FR-023).
    private static readonly SeedRequest[] Requests =
    [
        new("seed-traveller-one", "seed-host-approved-es", ContactRequestStates.Pending, 30, 2, 1, false),
        new("seed-traveller-one", "seed-host-approved-it", ContactRequestStates.Pending, 45, 3, 2, false),
        new("seed-traveller-one", "seed-host-approved-es", ContactRequestStates.Declined, 60, 2, 1, false),
        new("seed-traveller-two", "seed-host-approved-es", ContactRequestStates.Accepted, 20, 2, 2, true),
        new("seed-traveller-two", "seed-host-approved-it", ContactRequestStates.Expired, 10, 1, 1, false),
        new("seed-traveller-two", "seed-host-approved-it", ContactRequestStates.Pending, 90, 2, 1, false),
    ];

    private static SeedCounts Seed(AppDbContext db)
    {
        if (!db.Database.CanConnect())
        {
            throw new InvalidOperationException("The database is not reachable.");
        }

        var cities = SeedCities(db, out var createdCities);
        var accounts = 0;
        var listings = 0;
        accounts += EnsureAccount(db, "seed-moderator", "Seed-Moderator", ["es"], moderator: true) is null ? 0 : 1;
        foreach (var host in Hosts)
        {
            var created = EnsureAccount(db, host.Local, host.Pseudonym, host.Languages, moderator: false);
            accounts += created is null ? 0 : 1;
            var account = created ?? db.Set<Account>().Single(a => a.Email == Address(host.Local));
            listings += EnsureListing(db, account, cities[host.City], host);
        }

        foreach (var traveller in Travellers)
        {
            accounts += EnsureTraveller(db, traveller) is null ? 0 : 1;
        }

        var requests = 0;
        var stays = 0;
        foreach (var seed in Requests)
        {
            var (createdRequest, createdStay) = EnsureRequest(db, seed);
            requests += createdRequest;
            stays += createdStay;
        }

        return new SeedCounts(accounts, createdCities, listings, requests, stays);
    }

    private static Dictionary<string, long> SeedCities(AppDbContext db, out int created)
    {
        created = 0;
        var result = new Dictionary<string, long>(StringComparer.Ordinal);
        foreach (var seed in Cities)
        {
            var region = db.Set<Region>().FirstOrDefault(r => r.Code == seed.RegionCode);
            if (region is null)
            {
                region = new Region
                {
                    Code = seed.RegionCode,
                    Country = seed.Country,
                    NameEs = seed.RegionName,
                    NameIt = seed.RegionName,
                    NameEn = seed.RegionName,
                    IsOpen = true,
                };
                db.Add(region);
                db.SaveChanges();
            }

            var city = db.Set<City>().FirstOrDefault(c => c.RegionId == region.Id && c.Name == seed.CityName);
            if (city is null)
            {
                city = new City { RegionId = region.Id, Name = seed.CityName, Lat = seed.Lat, Lon = seed.Lon };
                db.Add(city);
                db.SaveChanges();
                created++;
            }

            result[seed.CityName] = city.Id;
        }

        return result;
    }

    private static Account? EnsureAccount(AppDbContext db, string local, string pseudonym, string[] languages, bool moderator)
    {
        var email = Address(local);
        if (db.Set<Account>().Any(a => a.Email == email))
        {
            return null;
        }

        var account = new Account
        {
            Email = email,
            Pseudonym = pseudonym,
            Languages = languages,
            InterfaceLanguage = languages[0],
            IsModerator = moderator,
            LastActivityOn = TodayInMadrid(),
        };
        db.Add(account);
        db.SaveChanges();
        return account;
    }

    private static Account? EnsureTraveller(AppDbContext db, SeedTraveller seed)
    {
        var email = Address(seed.Local);
        if (db.Set<Account>().Any(a => a.Email == email))
        {
            return null;
        }

        var account = new Account
        {
            Email = email,
            Pseudonym = seed.Pseudonym,
            Languages = ["en"],
            InterfaceLanguage = "en",
            IsTraveller = true,
            Bike = seed.Bike,
            LastActivityOn = TodayInMadrid(),
        };
        db.Add(account);
        db.SaveChanges();
        return account;
    }

    // The message names the seed row, so a second run finds it and adds nothing.
    private static (int Request, int Stay) EnsureRequest(AppDbContext db, SeedRequest seed)
    {
        var travellerId = db.Set<Account>().Where(a => a.Email == Address(seed.Traveller)).Select(a => a.Id).Single();
        var hostId = db.Set<Account>().Where(a => a.Email == Address(seed.Host)).Select(a => a.Id).Single();
        var listingId = db.Set<Listing>().Where(l => l.HostId == hostId).Select(l => l.Id).Single();
        var message = $"Synthetic request ({seed.State}) from {seed.Traveller} to {seed.Host}.";
        if (db.Set<ContactRequest>().Any(r => r.TravellerId == travellerId && r.ListingId == listingId && r.Message == message))
        {
            return (0, 0);
        }

        var arrival = TodayInMadrid().AddDays(seed.ArrivalInDays);
        var departure = arrival.AddDays(seed.Nights);
        db.Add(new ContactRequest
        {
            TravellerId = travellerId,
            HostId = hostId,
            ListingId = listingId,
            ArrivalOn = arrival,
            DepartureOn = departure,
            People = (short)seed.People,
            Message = message,
            State = seed.State,
            SentAt = TimeProvider.System.GetUtcNow(),
        });
        var stay = 0;
        if (seed.Stay && !db.Set<StayRecord>().Any(s => s.HostId == hostId && s.TravellerId == travellerId && s.ArrivalOn == arrival))
        {
            db.Add(new StayRecord { HostId = hostId, TravellerId = travellerId, ArrivalOn = arrival, DepartureOn = departure });
            stay = 1;
        }

        db.SaveChanges();
        return (1, stay);
    }

    private static int EnsureListing(AppDbContext db, Account host, long cityId, SeedHost seed)
    {
        if (db.Set<Listing>().Any(l => l.HostId == host.Id))
        {
            return 0;
        }

        db.Add(new Listing
        {
            HostId = host.Id,
            CityId = cityId,
            OffersSofa = true,
            OffersRoom = seed.Status == ListingStatuses.Approved,
            MaxPeople = 2,
            MaxNights = 3,
            BikeSpace = true,
            HouseRules = seed.HouseRules,
            Status = seed.Status,
            RejectionReason = seed.Reason,
        });
        db.SaveChanges();
        return 1;
    }

    private static DateOnly TodayInMadrid() => TimeProvider.System.TodayInMadrid();
}
