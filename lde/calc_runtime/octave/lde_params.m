function p = lde_params()
  % LDE: параметры расчёта из calc.toml ([params]) — структура: p.PRF, p.N, ...
  f = getenv('LDE_PARAMS');
  if isempty(f)
    p = struct();
    return;
  end
  p = jsondecode(fileread(f));
  if isempty(p)
    p = struct();
  end
end
