using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class CityConfiguration : IEntityTypeConfiguration<City>
{
    public void Configure(EntityTypeBuilder<City> builder)
    {
        builder.HasKey(c => c.Id);
        builder.Property(c => c.Name).IsRequired().HasMaxLength(100);
        builder.Property(c => c.Lat).HasPrecision(7, 4);
        builder.Property(c => c.Lon).HasPrecision(7, 4);
        builder.HasOne<Region>().WithMany().HasForeignKey(c => c.RegionId).OnDelete(DeleteBehavior.Restrict);
        builder.HasIndex(c => new { c.RegionId, c.Name }).IsUnique();
        builder.ToTable(t =>
        {
            t.HasCheckConstraint("ck_city_lat_range", "lat BETWEEN -90 AND 90");
            t.HasCheckConstraint("ck_city_lon_range", "lon BETWEEN -180 AND 180");
        });
    }
}
