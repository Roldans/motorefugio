using System.Security.Cryptography;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data.Entities;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// Synthetic geography only: region codes and city names are random so tests never collide in a shared database.
public static class ListingTestSupport
{
    public static async Task<City> AddCityAsync(AppFactory factory, bool regionOpen = true, string country = "ES", long? regionId = null, decimal lat = 40.4168m, decimal lon = -3.7038m)
    {
        var suffix = Convert.ToHexString(RandomNumberGenerator.GetBytes(4)).ToLowerInvariant();
        var region = new Region
        {
            Code = "T" + suffix,
            Country = country,
            NameEs = "Region " + suffix,
            NameIt = "Region " + suffix,
            NameEn = "Region " + suffix,
            IsOpen = regionOpen,
        };
        await using var db = factory.CreateDbContext();
        if (regionId is null)
        {
            db.Add(region);
            await db.SaveChangesAsync(TestContext.Current.CancellationToken);
        }

        var city = new City { RegionId = regionId ?? region.Id, Name = "City " + suffix, Lat = lat, Lon = lon };
        db.Add(city);
        await db.SaveChangesAsync(TestContext.Current.CancellationToken);
        return city;
    }

    public static Listing NewListing(long hostId, long cityId, Action<Listing>? configure = null)
    {
        var listing = new Listing
        {
            HostId = hostId,
            CityId = cityId,
            OffersSofa = true,
            MaxPeople = 2,
            MaxNights = 3,
            HouseRules = "Quiet after ten.",
            Status = ListingStatuses.Pending,
        };
        configure?.Invoke(listing);
        return listing;
    }

    public static async Task InsertAsync(AppFactory factory, params object[] entities)
    {
        await using var db = factory.CreateDbContext();
        db.AddRange(entities);
        await db.SaveChangesAsync(TestContext.Current.CancellationToken);
    }

    // Runs the write and returns the PostgreSQL error it raised, failing the test when it raised none.
    public static async Task<PostgresException> ViolationOfAsync(Func<Task> write)
    {
        var ex = await Assert.ThrowsAsync<DbUpdateException>(write);
        return Assert.IsType<PostgresException>(ex.InnerException);
    }
}
