function f = lde_out(name)
  % LDE: путь к выходу расчёта (каталог out/): print(gcf, lde_out('fig1.png'), '-dpng', '-r200')
  d = getenv('LDE_OUT');
  if isempty(d)
    d = fullfile(pwd, 'out');
  end
  if ~exist(d, 'dir')
    mkdir(d);
  end
  if nargin < 1 || isempty(name)
    f = d;
  else
    f = fullfile(d, name);
  end
end
