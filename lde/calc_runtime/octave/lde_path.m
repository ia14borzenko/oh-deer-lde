function f = lde_path(rel)
  % LDE: путь к файлу проекта (данные, выходы других расчётов): lde_path('data/raw.csv')
  root = getenv('LDE_PROJECT');
  if isempty(root)
    root = pwd;
  end
  f = fullfile(root, rel);
end
