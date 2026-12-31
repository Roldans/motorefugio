using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class RegionConfiguration : IEntityTypeConfiguration<Region>
{
    public void Configure(EntityTypeBuilder<Region> builder)
    {
        builder.HasKey(r => r.Id);
        builder.Property(r => r.Code).IsRequired().HasMaxLength(10);
        builder.Property(r => r.Country).IsRequired().HasMaxLength(2);
        builder.Property(r => r.NameEs).IsRequired().HasMaxLength(100);
        builder.Property(r => r.NameIt).IsRequired().HasMaxLength(100);
        builder.Property(r => r.NameEn).IsRequired().HasMaxLength(100);
        builder.HasIndex(r => r.Code).IsUnique();
        builder.ToTable(t => t.HasCheckConstraint("ck_region_country", "country IN ('ES', 'IT')"));
    }
}
