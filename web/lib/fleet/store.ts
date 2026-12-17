/** In-process sample fleet store (SQLite-equivalent) for the published web app. */

export type VehicleStatus = "active" | "maintenance" | "retired";
export type TripStatus = "planned" | "in_progress" | "done" | "cancelled";

export interface Vehicle {
  id: number;
  plate_number: string;
  vehicle_type: string;
  capacity_tons: number;
  status: VehicleStatus;
  notes: string;
}

export interface Driver {
  id: number;
  full_name: string;
  phone: string;
  license_number: string;
  active: boolean;
}

export interface Trip {
  id: number;
  vehicle_id: number;
  driver_id: number;
  destination: string;
  cargo: string;
  status: TripStatus;
  notes: string;
}

export interface Maintenance {
  id: number;
  vehicle_id: number;
  title: string;
  status: string;
  cost_vnd: number;
  notes: string;
}

const g = globalThis as unknown as {
  fleetStore?: {
    vehicles: Vehicle[];
    drivers: Driver[];
    trips: Trip[];
    maintenance: Maintenance[];
    seq: number;
  };
};

function store() {
  if (!g.fleetStore) {
    g.fleetStore = {
      seq: 100,
      vehicles: [
        {
          id: 1,
          plate_number: "51C-12345",
          vehicle_type: "xe tải",
          capacity_tons: 15,
          status: "active",
          notes: "Chở cám xuất kho",
        },
        {
          id: 2,
          plate_number: "51C-67890",
          vehicle_type: "xe container",
          capacity_tons: 20,
          status: "maintenance",
          notes: "Đang bảo dưỡng định kỳ",
        },
        {
          id: 3,
          plate_number: "60C-11111",
          vehicle_type: "xe tải",
          capacity_tons: 10,
          status: "active",
          notes: "Tuyến Đồng Nai",
        },
      ],
      drivers: [
        {
          id: 1,
          full_name: "Nguyễn Văn An",
          phone: "0901000001",
          license_number: "B2-123456",
          active: true,
        },
        {
          id: 2,
          full_name: "Trần Minh Bảo",
          phone: "0901000002",
          license_number: "C-654321",
          active: true,
        },
      ],
      trips: [
        {
          id: 1,
          vehicle_id: 1,
          driver_id: 1,
          destination: "Đại lý Bình Dương",
          cargo: "cám lợn",
          status: "planned",
          notes: "",
        },
        {
          id: 2,
          vehicle_id: 3,
          driver_id: 2,
          destination: "Trại heo Long An",
          cargo: "cám lợn",
          status: "in_progress",
          notes: "Giao buổi sáng",
        },
      ],
      maintenance: [
        {
          id: 1,
          vehicle_id: 2,
          title: "Thay nhớt + lọc gió",
          status: "in_progress",
          cost_vnd: 2500000,
          notes: "",
        },
      ],
    };
  }
  return g.fleetStore;
}

export const READ_TOOLS = new Set([
  "list_vehicles",
  "search_vehicles",
  "get_vehicle",
  "list_drivers",
  "search_drivers",
  "get_driver",
  "list_trips",
  "search_trips",
  "get_trip",
  "list_maintenance",
  "get_maintenance",
]);

export const WRITE_TOOLS = new Set([
  "create_vehicle",
  "update_vehicle",
  "create_driver",
  "update_driver",
  "create_trip",
  "update_trip",
  "create_maintenance",
  "update_maintenance",
]);

export function isReadOnly(tool: string): boolean {
  return READ_TOOLS.has(tool);
}

export function requiresApproval(tool: string): boolean {
  return !isReadOnly(tool);
}

export function runTool(name: string, args: Record<string, unknown>): unknown {
  const s = store();
  switch (name) {
    case "list_vehicles": {
      const status = args.status as string | undefined;
      return s.vehicles.filter((v) => !status || v.status === status).slice(0, Number(args.limit ?? 50));
    }
    case "search_vehicles": {
      const q = String(args.query ?? "").toLowerCase();
      return s.vehicles
        .filter(
          (v) =>
            v.plate_number.toLowerCase().includes(q) ||
            v.vehicle_type.toLowerCase().includes(q) ||
            v.notes.toLowerCase().includes(q),
        )
        .slice(0, Number(args.limit ?? 50));
    }
    case "get_vehicle":
      return s.vehicles.find((v) => v.id === Number(args.vehicle_id)) ?? { error: "not_found" };
    case "create_vehicle": {
      const v: Vehicle = {
        id: ++s.seq,
        plate_number: String(args.plate_number),
        vehicle_type: String(args.vehicle_type),
        capacity_tons: Number(args.capacity_tons),
        status: (args.status as VehicleStatus) || "active",
        notes: String(args.notes ?? ""),
      };
      s.vehicles.unshift(v);
      return v;
    }
    case "update_vehicle": {
      const v = s.vehicles.find((x) => x.id === Number(args.vehicle_id));
      if (!v) return { error: "not_found" };
      Object.assign(v, {
        ...(args.plate_number != null ? { plate_number: String(args.plate_number) } : {}),
        ...(args.vehicle_type != null ? { vehicle_type: String(args.vehicle_type) } : {}),
        ...(args.capacity_tons != null ? { capacity_tons: Number(args.capacity_tons) } : {}),
        ...(args.status != null ? { status: args.status as VehicleStatus } : {}),
        ...(args.notes != null ? { notes: String(args.notes) } : {}),
      });
      return v;
    }
    case "list_drivers": {
      const active = args.active as boolean | undefined;
      return s.drivers
        .filter((d) => active === undefined || d.active === active)
        .slice(0, Number(args.limit ?? 50));
    }
    case "search_drivers": {
      const q = String(args.query ?? "").toLowerCase();
      return s.drivers.filter(
        (d) =>
          d.full_name.toLowerCase().includes(q) ||
          d.phone.includes(q) ||
          d.license_number.toLowerCase().includes(q),
      );
    }
    case "get_driver":
      return s.drivers.find((d) => d.id === Number(args.driver_id)) ?? { error: "not_found" };
    case "create_driver": {
      const d: Driver = {
        id: ++s.seq,
        full_name: String(args.full_name),
        phone: String(args.phone ?? ""),
        license_number: String(args.license_number ?? ""),
        active: args.active !== false,
      };
      s.drivers.unshift(d);
      return d;
    }
    case "update_driver": {
      const d = s.drivers.find((x) => x.id === Number(args.driver_id));
      if (!d) return { error: "not_found" };
      Object.assign(d, {
        ...(args.full_name != null ? { full_name: String(args.full_name) } : {}),
        ...(args.phone != null ? { phone: String(args.phone) } : {}),
        ...(args.license_number != null ? { license_number: String(args.license_number) } : {}),
        ...(args.active != null ? { active: Boolean(args.active) } : {}),
      });
      return d;
    }
    case "list_trips": {
      const status = args.status as string | undefined;
      return s.trips.filter((t) => !status || t.status === status);
    }
    case "search_trips": {
      const q = String(args.query ?? "").toLowerCase();
      return s.trips.filter(
        (t) =>
          t.destination.toLowerCase().includes(q) ||
          t.cargo.toLowerCase().includes(q) ||
          t.notes.toLowerCase().includes(q),
      );
    }
    case "get_trip":
      return s.trips.find((t) => t.id === Number(args.trip_id)) ?? { error: "not_found" };
    case "create_trip": {
      const t: Trip = {
        id: ++s.seq,
        vehicle_id: Number(args.vehicle_id),
        driver_id: Number(args.driver_id),
        destination: String(args.destination),
        cargo: String(args.cargo ?? "cám lợn"),
        status: (args.status as TripStatus) || "planned",
        notes: String(args.notes ?? ""),
      };
      s.trips.unshift(t);
      return t;
    }
    case "update_trip": {
      const t = s.trips.find((x) => x.id === Number(args.trip_id));
      if (!t) return { error: "not_found" };
      Object.assign(t, {
        ...(args.vehicle_id != null ? { vehicle_id: Number(args.vehicle_id) } : {}),
        ...(args.driver_id != null ? { driver_id: Number(args.driver_id) } : {}),
        ...(args.destination != null ? { destination: String(args.destination) } : {}),
        ...(args.cargo != null ? { cargo: String(args.cargo) } : {}),
        ...(args.status != null ? { status: args.status as TripStatus } : {}),
        ...(args.notes != null ? { notes: String(args.notes) } : {}),
      });
      return t;
    }
    case "list_maintenance": {
      const vehicleId = args.vehicle_id as number | undefined;
      const status = args.status as string | undefined;
      return s.maintenance.filter(
        (m) =>
          (vehicleId === undefined || m.vehicle_id === Number(vehicleId)) &&
          (!status || m.status === status),
      );
    }
    case "get_maintenance":
      return (
        s.maintenance.find((m) => m.id === Number(args.record_id)) ?? { error: "not_found" }
      );
    case "create_maintenance": {
      const m: Maintenance = {
        id: ++s.seq,
        vehicle_id: Number(args.vehicle_id),
        title: String(args.title),
        status: String(args.status ?? "scheduled"),
        cost_vnd: Number(args.cost_vnd ?? 0),
        notes: String(args.notes ?? ""),
      };
      s.maintenance.unshift(m);
      return m;
    }
    case "update_maintenance": {
      const m = s.maintenance.find((x) => x.id === Number(args.record_id));
      if (!m) return { error: "not_found" };
      Object.assign(m, {
        ...(args.title != null ? { title: String(args.title) } : {}),
        ...(args.status != null ? { status: String(args.status) } : {}),
        ...(args.cost_vnd != null ? { cost_vnd: Number(args.cost_vnd) } : {}),
        ...(args.notes != null ? { notes: String(args.notes) } : {}),
      });
      return m;
    }
    default:
      return { error: `unknown_tool:${name}` };
  }
}

/** Heuristic router when LLM_API_KEY chưa có — demo sample data. */
export function routeWithoutLlm(message: string): {
  reply: string;
  tool?: { name: string; arguments: Record<string, unknown> };
} {
  const m = message.toLowerCase();
  if (m.includes("tài xế") || m.includes("driver")) {
    return {
      reply: "Đang lấy danh sách tài xế.",
      tool: { name: "list_drivers", arguments: { active: true } },
    };
  }
  if (m.includes("chuyến") || m.includes("giao")) {
    return {
      reply: "Đang lấy danh sách chuyến giao cám.",
      tool: { name: "list_trips", arguments: {} },
    };
  }
  if (m.includes("bảo dưỡng") || m.includes("bảo trì")) {
    return {
      reply: "Đang lấy phiếu bảo dưỡng.",
      tool: { name: "list_maintenance", arguments: {} },
    };
  }
  if (m.includes("thêm xe") || m.includes("tạo xe") || m.includes("create vehicle")) {
    const plate = message.match(/[0-9]{2}[A-Z]-?\d{4,5}/i)?.[0] ?? "51C-00000";
    return {
      reply: "Chuẩn bị tạo xe mới — cần bạn duyệt.",
      tool: {
        name: "create_vehicle",
        arguments: {
          plate_number: plate.toUpperCase(),
          vehicle_type: "xe tải",
          capacity_tons: 10,
        },
      },
    };
  }
  if (m.includes("tìm") || m.includes("search") || m.includes("container")) {
    const q = m.includes("container") ? "container" : message.replace(/tìm|xe|cho|đi/gi, "").trim();
    return {
      reply: "Đang tìm xe…",
      tool: { name: "search_vehicles", arguments: { query: q || "xe" } },
    };
  }
  return {
    reply: "Đang liệt kê xe trong đội xe nhà máy cám.",
    tool: { name: "list_vehicles", arguments: {} },
  };
}
