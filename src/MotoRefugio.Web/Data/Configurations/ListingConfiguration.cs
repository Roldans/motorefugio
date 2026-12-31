using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class ListingConfiguration : IEntityTypeConfiguration<Listing>
{
    public void Configure(EntityTypeBuilder<Listing> builder)
    {
        builder.HasKey(l => l.Id);
        builder.Property(l => l.HouseRules).IsRequired().HasMaxLength(1000);
        builder.Property(l => l.Status).IsRequired();
        builder.HasOne<Account>().WithMany().HasForeignKey(l => l.HostId).OnDelete(DeleteBehavior.Cascade);
        builder.HasOne<City>().WithMany().HasForeignKey(l => l.CityId).OnDelete(DeleteBehavior.Restrict);
        builder.HasIndex(l => l.HostId).IsUnique();
        builder.HasIndex(l => l.CityId);
        builder.ToTable(t =>
        {
            t.HasCheckConstraint("ck_listing_offers_something", "offers_sofa OR offers_room OR offers_tent");
            t.HasCheckConstraint("ck_listing_max_people", "max_people BETWEEN 1 AND 5");
            t.HasCheckConstraint("ck_listing_max_nights", "max_nights BETWEEN 1 AND 7");
            t.HasCheckConstraint("ck_listing_status", "status IN ('pending', 'approved', 'rejected', 'paused')");
            t.HasCheckConstraint(
                "ck_listing_rejection_reason",
                "status <> 'rejected' OR (rejection_reason IS NOT NULL AND rejection_reason ~ '[^[:space:]]')");
        });
    }
}
