import { Discovery } from "@/components/discovery";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ query?: string | string[]; cuisine?: string | string[] }>;
}) {
  const params = await searchParams;
  const initialQuery = typeof params.query === "string" ? params.query : "";
  const initialCuisine = typeof params.cuisine === "string" ? params.cuisine : "";
  return <Discovery initialQuery={initialQuery} initialCuisine={initialCuisine} />;
}
