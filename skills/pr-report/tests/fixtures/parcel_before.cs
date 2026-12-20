public class ParcelMapper
{
    public int Count(Basket basket)
    {
        return basket.Items.Count;
    }

    public decimal Weigh(Basket basket)
    {
        var total = 0m;
        foreach (var item in basket.Items)
        {
            total += item.Weight;
        }

        return total;
    }

    public string Label0(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label1(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label2(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label3(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label4(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label5(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label6(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label7(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label8(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label9(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label10(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label11(Parcel parcel)
    {
        return parcel.Name;
    }

    public string Label12(Parcel parcel)
    {
        return parcel.Name;
    }

}
